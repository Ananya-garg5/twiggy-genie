import json

with open("data/intents.json", encoding="utf-8") as file:
    intents = json.load(file)

for item in intents:
    print("\n" + "=" * 70)
    print("INTENT:", item["id"])
    print("PROFILE:", item["profile"])
    print("REQUEST:", item["text"])
    print("EXPECTED:", item["expect"])
