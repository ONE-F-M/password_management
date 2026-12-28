# -*- coding: utf-8 -*-
# Copyright (c) 2020, ONE FM and Contributors
# See license.txt
import frappe
from frappe.client import get, get_list, get_password
from frappe.desk.form.save import savedocs
from frappe.handler import run_doc_method
from frappe.permissions import get_doc_permissions
from frappe.share import add as add_share
from frappe.tests.utils import FrappeTestCase

OWNER, LISTED, OTHER, MANAGER = [f"pm-{name}@example.com" for name in ("owner", "listed", "other", "manager")]
SECRET = "Dummy#Secret1"


class TestPasswordManagement(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		for email in (OWNER, LISTED, OTHER, MANAGER):
			if not frappe.db.exists("User", email):
				frappe.get_doc({
					"doctype": "User", "email": email, "first_name": email.split("@")[0], "send_welcome_email": 0
				}).insert(ignore_permissions=True)
			# ERPNext removes the Employee role on save from users without an Employee record.
			frappe.get_doc({
				"doctype": "Has Role", "parent": email, "parenttype": "User", "parentfield": "roles",
				"role": "System Manager" if email == MANAGER else "Employee",
			}).db_insert()
			frappe.clear_cache(user=email)

	def setUp(self):
		self.set_user(OWNER)
		self.record = make_password_record(user_list=[{"user": LISTED}])

	def set_user(self, user):
		self.addCleanup(frappe.set_user, "Administrator")
		frappe.set_user(user)

	def call(self, method, doc, args=None):
		frappe.local.request = frappe._dict(method="POST")
		frappe.local.response = frappe._dict(docs=[])
		run_doc_method(method, docs=frappe.as_json(doc), args=frappe.as_json(args or {}))
		return frappe.response.get("message")

	def sent_copy(self, **changes):
		return {**frappe.get_doc("Password Management", self.record.name).as_dict(convert_dates_to_str=True), **changes}

	def visible_records(self):
		return frappe.get_list("Password Management", {"name": self.record.name}, pluck="name")

	def test_owner_and_listed_user_can_read_the_password(self):
		for user in (OWNER, LISTED):
			self.set_user(user)
			self.assertEqual(self.call("get_my_password", self.sent_copy()), SECRET)
			self.assertEqual(self.visible_records(), [self.record.name])

	def test_other_users_cannot_open_or_list_the_record(self):
		self.set_user(OTHER)
		for ptype in ("read", "write", "delete", "share", "export"):
			self.assertFalse(self.record.has_permission(ptype), ptype)
		self.assertEqual(self.visible_records(), [])

	def test_list_rows_are_visible_only_with_their_record(self):
		row_name = self.record.user_list[0].name
		for user, rows in ((OWNER, [row_name]), (LISTED, [row_name]), (MANAGER, [row_name]), (OTHER, [])):
			self.set_user(user)
			found = get_list(
				"Password Management User", fields=["name"], filters={"parent": self.record.name},
				parent="Password Management",
			)
			self.assertEqual([d.name for d in found], rows, user)

	def test_single_list_row_opens_only_with_its_record(self):
		row_name = self.record.user_list[0].name
		for key in ({"name": row_name}, {"filters": {"parent": self.record.name}}):
			for user in (OWNER, LISTED, MANAGER):
				self.set_user(user)
				self.assertEqual(get("Password Management User", parent="Password Management", **key)["name"], row_name)
			self.set_user(OTHER)
			self.assertRaises(
				frappe.PermissionError, get, "Password Management User", parent="Password Management", **key
			)

	def test_system_manager_can_open_and_list_but_not_change_the_record(self):
		self.set_user(MANAGER)
		self.assertTrue(self.record.has_permission("read"))
		self.assertEqual(self.visible_records(), [self.record.name])
		for ptype in ("write", "delete", "share", "export"):
			self.assertFalse(self.record.has_permission(ptype), ptype)
		changed = self.sent_copy(user_list=[{"doctype": "Password Management User", "user": MANAGER}])
		self.assertRaises(frappe.PermissionError, savedocs, frappe.as_json(changed), "Save")

	def test_record_cannot_be_shared(self):
		self.set_user("Administrator")
		with self.assertRaisesRegex(frappe.ValidationError, "cannot be shared"):
			add_share("Password Management", self.record.name, OTHER, write=1)
		self.assertFalse(self.record.has_permission("read", user=OTHER))

	def test_form_loads_with_read_permission_only_for_allowed_users(self):
		for user, allowed in ((OWNER, True), (LISTED, True), (MANAGER, True), (OTHER, False)):
			self.assertEqual(bool(get_doc_permissions(self.record, user=user).get("read")), allowed, user)

	def test_other_user_cannot_add_themselves_to_the_saved_list(self):
		self.set_user(OTHER)
		changed = self.sent_copy(user_list=[{"doctype": "Password Management User", "user": OTHER}])
		self.assertRaises(frappe.PermissionError, savedocs, frappe.as_json(changed), "Save")

	def test_other_user_cannot_change_list_rows_directly(self):
		values = {"parenttype": "Password Management", "parentfield": "user_list", "user": OTHER}
		row_name = self.record.user_list[0].name
		self.set_user(OTHER)
		own_record = make_password_record(user_list=[{"user": LISTED}])
		new_row = frappe.new_doc("Password Management User", parent=self.record.name, **values)
		self.assertRaises(frappe.PermissionError, new_row.insert)
		saved_row = frappe.get_doc("Password Management User", row_name)
		saved_row.user = OTHER
		self.assertRaises(frappe.PermissionError, saved_row.save)
		moved_row = frappe.get_doc("Password Management User", own_record.user_list[0].name)
		moved_row.update({"parent": self.record.name, "user": OTHER})
		self.assertRaises(frappe.PermissionError, moved_row.save)
		self.assertRaises(frappe.PermissionError, frappe.delete_doc, "Password Management User", row_name)
		self.assertFalse(self.record.has_permission("read"))

	def test_edited_browser_copy_does_not_reveal_the_password(self):
		listed = [{"doctype": "Password Management User", "user": OTHER}]
		self.set_user(OTHER)
		for changes in ({"user_list": listed}, {"credentials_owner": OTHER}, {"user_list": listed, "__islocal": 1}):
			self.assertRaises(frappe.PermissionError, self.call, "get_my_password", self.sent_copy(**changes))
			self.assertRaises(
				frappe.PermissionError, self.call, "set_new_password", self.sent_copy(**changes),
				{"old_password": SECRET, "new_password": "Another#Pass2"},
			)

	def test_system_manager_cannot_get_the_password(self):
		self.set_user(MANAGER)
		self.assertEqual(set(self.sent_copy()["password"]), {"*"})
		self.assertRaises(frappe.PermissionError, self.call, "get_my_password", self.sent_copy())
		self.assertRaises(
			frappe.PermissionError, self.call, "set_new_password", self.sent_copy(),
			{"old_password": SECRET, "new_password": "Another#Pass2"},
		)
		self.assertRaises(frappe.PermissionError, get_password, "Password Management", self.record.name, "password")

	def test_listed_user_can_replace_the_password_but_not_edit_the_record(self):
		self.set_user(LISTED)
		self.assertFalse(self.record.has_permission("write"))
		args = {"old_password": SECRET, "new_password": "Another#Pass2"}
		self.assertTrue(self.call("set_new_password", self.sent_copy(), args))
		self.assertEqual(self.call("get_my_password", self.sent_copy()), "Another#Pass2")

	def test_owner_can_edit_the_list_and_hand_over_the_record(self):
		doc = frappe.get_doc("Password Management", self.record.name)
		doc.append("user_list", {"user": OTHER})
		doc.credentials_owner = LISTED
		doc.save()
		self.assertTrue(doc.has_permission("read", user=OTHER))
		self.assertTrue(doc.has_permission("write", user=LISTED))
		self.assertFalse(doc.has_permission("read", user=OWNER))

	def test_record_without_owner_stays_closed(self):
		self.record.db_set("credentials_owner", None)
		self.assertFalse(self.record.has_permission("read", user=OTHER))
		self.assertTrue(self.record.has_permission("write", user="Administrator"))


def make_password_record(**kwargs):
	return frappe.get_doc({
		"doctype": "Password Management", "password_management": frappe.generate_hash(length=12),
		"username": "dummy", "password": SECRET, "url": "https://example.com", **kwargs,
	}).insert()
