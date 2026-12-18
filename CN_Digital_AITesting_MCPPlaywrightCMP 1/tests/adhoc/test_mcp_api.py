"""通过 /intune 路径测试 structured_intent_executor"""
import requests
import json

# /intune 路径暴露 intune_mcp，注册了 structured_intent_executor
url = "http://localhost:8002/intune/mcp"
headers = {
    "Content-Type": "application/json",
    "Accept": "application/json, text/event-stream"
}

# Initialize
init_payload = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2024-11-05",
        "capabilities": {},
        "clientInfo": {"name": "test-client", "version": "1.0"}
    }
}
resp = requests.post(url, json=init_payload, headers=headers, timeout=30)
print(f"Init: {resp.status_code}")

# List tools
list_payload = {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}
resp = requests.post(url, json=list_payload, headers=headers, timeout=30)
print(f"List: {resp.status_code}")
for line in resp.text.split('\n'):
    if line.startswith('data: '):
        data = json.loads(line[6:])
        if 'result' in data and 'tools' in data['result']:
            tools = data['result']['tools']
            print(f"Tools count: {len(tools)}")
            for t in tools[:5]:
                print(f"  - {t['name']}")
        break

# Call structured_intent_executor
intent = {
    "action": "click",
    "target": {
        "type": "menu_item",
        "semantic_locator": {
            "context": "menu",
            "label": "Group=>New group"
        }
    }
}
call_payload = {
    "jsonrpc": "2.0",
    "id": 3,
    "method": "tools/call",
    "params": {
        "name": "structured_intent_executor",
        "arguments": {"intent": json.dumps(intent)}
    }
}
resp = requests.post(url, json=call_payload, headers=headers, timeout=30)
print(f"\nCall: {resp.status_code}")
text = resp.text
print(f"Response length: {len(text)}")
if "P5-Fix-Button" in text:
    print("✓ Has P5-Fix-Button")
else:
    print("✗ No P5-Fix-Button")
if "P5-Fix-BladeWait" in text:
    print("✓ Has P5-Fix-BladeWait")
else:
    print("✗ No P5-Fix-BladeWait")
if "_intune_navigate_sidebar" in text:
    print("✓ Has _intune_navigate_sidebar")
# 打印关键部分
for line in text.split('\n'):
    if line.startswith('data: '):
        print(f"\n=== Data (first 1000 chars) ===")
        print(line[6:1006])
        break
