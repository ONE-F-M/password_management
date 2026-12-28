# -*- coding: utf-8 -*-
# Copyright (c) 2020, ONE FM and contributors
# For license information, please see license.txt

from __future__ import unicode_literals
import frappe, re
from frappe.model.document import Document
from frappe import _
from frappe.utils import cstr
from frappe.utils.password import get_decrypted_password, set_encrypted_password

class PasswordManagement(Document):
	def validate(self):
		self.validate_my_url(True)
		self.validate_strong_password()
		self.set_credentials_owner()
		self.flag_password_change()

	def flag_password_change(self):
		"""Remember that the password is being changed through a normal save.

		Passwords are kept in the `__Auth` table, the document column only holds a
		`*****` mask, so the version diff cannot describe the change by itself.
		"""
		self.flags.password_changed = bool(
			not self.is_new() and self.password and not self.is_dummy_password(self.password)
		)

	def on_update(self):
		if self.flags.password_changed:
			self.log_password_change()

	def log_password_change(self):
		"""Add a timeline entry so a password change is visible in the document history."""
		self.add_comment("Info", _("Password changed by {0}").format(frappe.session.user))

	def validate_share(self, docshare):
		frappe.throw(_("Password records cannot be shared. The owner can add people to the User List."))

	@frappe.whitelist()
	def check_my_password_strength(self):
		if self.password:
			return get_password_strength(self.password)
		return False

	@frappe.whitelist()
	def validate_my_url(self, throw=False):
		if self.url:
			valid_url_schemes = ("http", "https")
			return frappe.utils.validate_url(self.url, throw=throw, valid_schemes=valid_url_schemes)

	def set_credentials_owner(self):
		if not self.credentials_owner:
			self.credentials_owner = self.owner

	def validate_strong_password(self):
		if self.password and self.ensure_strong_password:
			my_password = self.password
			if not self.is_new():
				my_password = get_decrypted_password(self.doctype, self.name, 'password', raise_exception=True)
			self.password_strength = get_password_strength(my_password)
			if self.ensure_strong_password and self.password_strength != "Strong":
				frappe.throw(_("Password is not good, Include symbols, numbers, lowercase and uppercase letters in the password"))

	@frappe.whitelist()
	def generate_password(self):
		return create_new_password()

	@frappe.whitelist()
	def set_new_password(self, old_password, new_password):
		if not can_read_password(self.name, frappe.session.user):
			frappe.throw(_("You have no permission to change the password."), frappe.PermissionError)
		if get_decrypted_password(self.doctype, self.name, 'password', raise_exception=True) == old_password:
			if self.ensure_strong_password and get_password_strength(new_password) != "Strong":
				frappe.throw(_("Password is not good, Include symbols, numbers, lowercase and uppercase letters in the password"))
			set_encrypted_password(self.doctype, self.name, new_password, 'password')
			# The password is stored in `__Auth`, the document column keeps only a mask.
			# Refresh it (and the strength) so the document reflects the new password.
			self.db_set({
				"password": "*" * len(new_password),
				"password_strength": get_password_strength(new_password)
			})
			self.log_password_change()
			self.reload()
			return True
		else:
			frappe.msgprint(_("Old Password is not valid, please fill correct Old Password to Set New Password.!!"))
			return False

	@frappe.whitelist()
	def get_my_password(self):
		if can_read_password(self.name, frappe.session.user):
			return get_decrypted_password(self.doctype, self.name, 'password', raise_exception=True)
		else:
			frappe.throw(_("You have no permission to view the password."), frappe.PermissionError)

	def get_password(self, fieldname="password", raise_exception=True):
		if is_saved(self.name) and not can_read_password(self.name, frappe.session.user):
			frappe.throw(_("You have no permission to view the password."), frappe.PermissionError)
		return super().get_password(fieldname, raise_exception)

@frappe.whitelist()
def get_password_strength(pwd):
	# ref: https://www.codespeedy.com/check-the-password-strength-in-python/
	if(len(pwd)>=8):
		# must contain one digit similarly we say that for lowercase, uppercase and special characters
		if(bool(re.match('((?=.*\d)(?=.*[a-z])(?=.*[A-Z])(?=.*[!@#$%^&*]).{8,30})', pwd))==True):
			return 'Strong'
		elif(bool(re.match('((\d*)([a-z]*)([A-Z]*)([!@#$%^&*]*).{8,30})', pwd))==True):
			return 'Good'
	else:
		return 'Weak'

@frappe.whitelist()
def validate_url(url):
	regex = re.compile(
        r'^(?:http|ftp)s?://' # http:// or https://
        r'(?:(?:[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?\.)+(?:[A-Z]{2,6}\.?|[A-Z0-9-]{2,}\.?)|' #domain...
        r'localhost|' #localhost...
        r'\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})' # ...or ip
        r'(?::\d+)?' # optional port
        r'(?:/?|[/?]\S+)$', re.IGNORECASE)

	if(bool(re.match(regex, url))==True):
		return True
	return False

@frappe.whitelist()
def create_new_password():
	import random
	str = "abcdefghijklmnopqrstuvwxyz01234567890ABCDEFGHIJKLMNOPQRSTUVWXYZ!@#$%^&*()?"
	pwd = "".join(random.sample(str, 8))
	while get_password_strength(pwd) != "Strong":
		pwd = "".join(random.sample(str, 8))
	return pwd

def has_permission(doc, ptype="read", user=None):
	user = user or frappe.session.user
	if not is_saved(doc.name):
		return True
	# Frappe sends no ptype when it loads the form.
	if ptype in (None, "read", "print", "email"):
		return "System Manager" in frappe.get_roles(user) or can_read_password(doc.name, user)
	return is_record_owner(doc.name, user)

def get_permission_query_conditions(user=None):
	user = user or frappe.session.user
	if "System Manager" in frappe.get_roles(user):
		return ""
	user = frappe.db.escape(user)
	return f"""(`tabPassword Management`.credentials_owner = {user}
		or exists (select 1 from `tabPassword Management User` listed
			where listed.parent = `tabPassword Management`.name
			and listed.parenttype = 'Password Management'
			and listed.user = {user}))"""

def can_read_password(name, user):
	# Always read the saved list: the document sent by the browser can be edited.
	return is_record_owner(name, user) or bool(frappe.db.exists("Password Management User", {
		"parent": cstr(name), "parenttype": "Password Management", "user": user
	}))

def is_record_owner(name, user):
	owner = frappe.db.get_value("Password Management", {"name": cstr(name)}, "credentials_owner")
	return user in ("Administrator", owner)

def is_saved(name):
	return bool(frappe.db.exists("Password Management", {"name": cstr(name)}))
