"""面向无模型凭据的本地试跑样例，只能由显式的“加载样例”操作创建。

Provide prebuilt flows that operators can load explicitly and simulate without model
credentials.
"""

BUYER_SELLER_RESOURCES = {
    "product_url": "https://www.carmax.com/cars",
    "seller_guide_url": "https://www.carmax.com/sell-my-car",
    "sales_team": "Sales",
    "sales_rep": "Alex Chen",
}

SAMPLES = {
    "new-contact-guide": {
        "name": "New contact guide",
        "prompt": "Only when a new contact texts DEMO, wait 20 minutes, then send the guide at https://example.com/guide.",
        "flow": {
            "trigger": {"type": "keyword", "keyword": "DEMO", "new_contact_only": True}, "entry": "delay",
            "nodes": [
                {"id": "delay", "type": "wait", "duration": 20, "unit": "minutes"},
                {"id": "guide", "type": "send_message", "text": "Here is your guide.", "link": "https://example.com/guide"},
            ],
            "edges": [{"from": "delay", "to": "guide"}],
        },
    },
    "buyer-seller": {
        "name": "Buyer or seller",
        "prompt": ("When a new contact messages us, ask if they are a buyer or a seller. "
                   "Send buyers our product page, then connect them with our sales representative. "
                   "Send sellers our selling guide."),
        "resources": BUYER_SELLER_RESOURCES,
        "flow": {
            "trigger": {"type": "new_contact_message"}, "entry": "ask_role",
            "nodes": [
                {"id": "ask_role", "type": "ask_question", "text": "Are you a buyer or a seller?", "save_as": "role"},
                {"id": "route", "type": "condition", "variable": "role", "match_mode": "choice"},
                {"id": "products", "type": "send_message",
                 "text": "Take a look at the cars here. I’ll bring a sales colleague into this chat to help you find one.",
                 "link": BUYER_SELLER_RESOURCES["product_url"], "resource_key": "product_url"},
                {"id": "sales", "type": "assign_to_team", "team": BUYER_SELLER_RESOURCES["sales_team"],
                 "assignee": BUYER_SELLER_RESOURCES["sales_rep"]},
                {"id": "guide", "type": "send_message",
                 "text": "Here’s a guide to selling your car. If anything is unclear as you read, "
                         "you can leave a question here.",
                 "link": BUYER_SELLER_RESOURCES["seller_guide_url"], "resource_key": "seller_guide_url"},
            ],
            "edges": [
                {"from": "ask_role", "to": "route"},
                {"from": "route", "to": "products", "equals": "buyer"},
                {"from": "products", "to": "sales"},
                {"from": "route", "to": "guide", "equals": "seller"},
            ],
        },
    },
    "demo-welcome": {
        "name": "Timed welcome",
        "prompt": "When a contact texts DEMO, send a welcome message, wait 10 minutes, then ask which product they want to see.",
        "flow": {
            "trigger": {"type": "keyword", "keyword": "DEMO"}, "entry": "welcome",
            "nodes": [
                {"id": "welcome", "type": "send_message", "text": "Welcome!"},
                {"id": "delay", "type": "wait", "duration": 10, "unit": "minutes"},
                {"id": "product", "type": "ask_question", "text": "Which product would you like to see?", "save_as": "product"},
            ],
            "edges": [{"from": "welcome", "to": "delay"}, {"from": "delay", "to": "product"}],
        },
    },
}
