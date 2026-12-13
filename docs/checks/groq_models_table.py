"""Print id, owner, active flag, modalities, context window and features from a saved Groq model list file.
Reads a docs/checks/groq_models_<stamp>.txt file only; makes no API call.

Run: python -B -I docs/checks/groq_models_table.py docs/checks/groq_models_<stamp>.txt
"""
import json
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
rows = [json.loads(l) for l in open(sys.argv[1], encoding="utf-8") if l.startswith("{")]
print(f"{'id':38s} {'owner':12s} {'active':6s} {'input':18s} {'output':10s} {'context':8s} features")
for d in rows:
    print(f"{str(d.get('id')):38s} {str(d.get('owned_by'))[:12]:12s} {str(d.get('active')):6s} "
          f"{str(d.get('input_modalities')):18s} {str(d.get('output_modalities')):10s} "
          f"{str(d.get('context_window')):8s} {d.get('supported_features')}")
print("ids whose input_modalities include image:",
      [d["id"] for d in rows if "image" in json.dumps(d.get("input_modalities"))])
print("ids with text input and text output:",
      [d["id"] for d in rows if "text" in json.dumps(d.get("input_modalities"))
       and "text" in json.dumps(d.get("output_modalities"))])
