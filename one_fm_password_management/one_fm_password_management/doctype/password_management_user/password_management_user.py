# -*- coding: utf-8 -*-
# Copyright (c) 2020, ONE FM and contributors
# For license information, please see license.txt

from __future__ import unicode_literals
import frappe
from frappe.model.document import Document

class PasswordManagementUser(Document):
	# These run only when a row is saved or deleted directly, where Frappe does not check the parent record.
	def validate(self):
		self.check_parent_permission()

	def on_trash(self):
		self.check_parent_permission()

	def check_parent_permission(self):
		saved_parent = frappe.db.get_value(self.doctype, {"name": self.name}, "parent")
		for parent in {self.parent, saved_parent or self.parent}:
			frappe.get_doc("Password Management", parent).check_permission("write")
