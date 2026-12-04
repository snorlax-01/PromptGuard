"""Example external plugin: detects a company employee ID such as "EMP-123456".

Enable it in ~/.promptguard/config.json (or the managed config):

    {
      "plugin_paths": ["/path/to/examples/plugins"],
      "plugins": ["corp_employee_id"],
      "detectors": {"employee_id": {"type": "employee_id", "enabled": true, "prefix": "EMP"}},
      "policy": {"prompt": {"by_type": {"EMPLOYEE_ID": "allow_with_ack"}}}
    }
"""
import re

from promptguard.core.interfaces import Detector, Finding


class EmployeeIdDetector(Detector):
    name = "employee_id"

    def __init__(self, config, ctx):
        super().__init__(config, ctx)
        prefix = re.escape(config.get("prefix", "EMP"))
        self.regex = re.compile(r"\b%s-\d{6}\b" % prefix)

    def detect(self, text):
        return [Finding(type="EMPLOYEE_ID", start=m.start(), end=m.end(), detector=self.name,
                        masked=m.group(0)[:4] + "******")
                for m in self.regex.finditer(text)]


def register(registry):
    registry.add("detector", "employee_id", EmployeeIdDetector)
