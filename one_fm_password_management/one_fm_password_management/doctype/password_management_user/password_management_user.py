# -*- coding: utf-8 -*-
# Copyright (c) 2020, ONE FM and contributors
# For license information, please see license.txt

from __future__ import unicode_literals
import frappe
from frappe.model.document import Document

from one_fm_password_management.one_fm_password_management.doctype.password_management.password_management import (
	get_permission_query_conditions as get_record_conditions,
)

class PasswordManagementUser(Document):
	def load_from_db(self):
		super().load_from_db()
		# Without the parent loaded, Frappe checks a single row by role only.
		self.parent_doc = frappe.get_doc("Password Management", self.parent)
		return self

	# These run only when a row is saved or deleted directly, where Frappe does not check the parent record.
	def validate(self):
		self.check_parent_permission()

	def on_trash(self):
		self.check_parent_permission()

	def check_parent_permission(self):
		saved_parent = frappe.db.get_value(self.doctype, {"name": self.name}, "parent")
		for parent in {self.parent, saved_parent or self.parent}:
			frappe.get_doc("Password Management", parent).check_permission("write")

def get_permission_query_conditions(user=None):
	conditions = get_record_conditions(user)
	if not conditions:
		return ""
	return f"""(`tabPassword Management User`.parenttype = 'Password Management'
		and `tabPassword Management User`.parent in (
			select `tabPassword Management`.name from `tabPassword Management` where {conditions}))"""
