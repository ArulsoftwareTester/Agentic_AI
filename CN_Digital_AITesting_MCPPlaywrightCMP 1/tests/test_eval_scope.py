"""Debug eval scope issue."""
import sys
sys.path.insert(0, ".")

# Test: does eval with generator expression have scope issues?
namespace = {
    "icon_name": "Labels display switch",
    "target_text": "switch",
    "len": len,
    "any": any,
    "all": all,
    "str": str,
    "bool": bool,
}

# Test 1: Simple eval (no generator)
condition1 = "icon_name"
print(f"Test 1 (simple): {bool(eval(condition1, {'__builtins__': {}}, namespace))}")

# Test 2: any() with list (no generator)
condition2 = "any([kw in icon_name.lower() for kw in ['labels', 'switch']])"
try:
    print(f"Test 2 (list comp): {bool(eval(condition2, {'__builtins__': {}}, namespace))}")
except Exception as e:
    print(f"Test 2 exception: {e}")

# Test 3: any() with generator
condition3 = "any(kw in icon_name.lower() for kw in ['labels', 'switch'])"
try:
    print(f"Test 3 (generator): {bool(eval(condition3, {'__builtins__': {}}, namespace))}")
except Exception as e:
    print(f"Test 3 exception: {e}")

# Test 4: any() with generator, icon_name in parens
condition4 = "any(kw in (icon_name or '').lower() for kw in ['labels', 'switch'])"
try:
    print(f"Test 4 (generator+parens): {bool(eval(condition4, {'__builtins__': {}}, namespace))}")
except Exception as e:
    print(f"Test 4 exception: {e}")

# Test 5: Pass namespace as globals (not locals)
condition5 = "any(kw in (icon_name or '').lower() for kw in ['labels', 'switch'])"
try:
    print(f"Test 5 (globals): {bool(eval(condition5, namespace))}")
except Exception as e:
    print(f"Test 5 exception: {e}")

# Test 6: Pass namespace as globals with __builtins__
condition6 = "any(kw in (icon_name or '').lower() for kw in ['labels', 'switch'])"
namespace6 = dict(namespace)
namespace6["__builtins__"] = {}
try:
    print(f"Test 6 (globals+builtins): {bool(eval(condition6, namespace6))}")
except Exception as e:
    print(f"Test 6 exception: {e}")
