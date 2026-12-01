"""Test-only simulation: leave jsonschema importable but hide its RFC3339 provider."""
import sys

sys.modules["rfc3339_validator"] = None