import os

# Tests must not pick up a real organisation-managed policy from this machine.
os.environ["PROMPTGUARD_MANAGED_CONFIG"] = os.path.join(os.path.dirname(__file__), "fixtures", "no-managed-config.json")
