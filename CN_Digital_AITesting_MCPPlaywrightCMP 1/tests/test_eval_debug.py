"""Quick test for eval with any() in namespace."""
import sys
sys.path.insert(0, ".")

from src.mcp_server.locator_engine import LocatorEngine
from unittest.mock import MagicMock
from src.mcp_server.config_loader import clear_cache

clear_cache()
engine = LocatorEngine(page=MagicMock(), project="default")

# Test 1: any() with match
condition1 = "icon_name and any(kw in (icon_name or '').lower() for kw in ['labels', 'switch'])"
result1 = engine._check_condition({"condition": condition1}, "Labels display switch", "switch")
print(f"Test 1 (should be True): {result1}")

# Test 2: any() without match
condition2 = "icon_name and any(kw in (icon_name or '').lower() for kw in ['search', 'filter'])"
result2 = engine._check_condition({"condition": condition2}, "Labels display switch", "switch")
print(f"Test 2 (should be False): {result2}")

# Test 3: Direct eval test
namespace = {
    "icon_name": "Labels display switch",
    "target_text": "switch",
    "len": len,
    "any": any,
    "all": all,
    "str": str,
    "bool": bool,
}
try:
    direct = bool(eval(condition2, {"__builtins__": {}}, namespace))
    print(f"Test 3 direct eval (should be False): {direct}")
except Exception as e:
    print(f"Test 3 direct eval exception: {e}")
