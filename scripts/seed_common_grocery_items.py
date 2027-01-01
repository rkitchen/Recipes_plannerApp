#!/usr/bin/env python3
"""
CLI script to manage common grocery items.
Supports a 3-step workflow:
  1. Generate a local CSV file of common grocery items using Gemini:
     python scripts/seed_common_grocery_items.py --generate-csv
  2. Manually edit the CSV file in Data/common_grocery_items.csv
  3. Sync the CSV file changes to Firestore:
     python scripts/seed_common_grocery_items.py --sync-firebase
"""

import sys
import os
import re
import json
import time
import argparse

# Ensure backend directory is in sys.path
sys.path.append(os.path.join(os.path.dirname(__file__), "..", "backend"))

# Load .env manually if running directly
dotenv_path = os.path.join(os.path.dirname(__file__), "..", "backend", ".env")
if os.path.exists(dotenv_path):
    try:
        from dotenv import load_dotenv
        load_dotenv(dotenv_path)
        print(f"Loaded environment variables from {dotenv_path}")
    except ImportError:
        pass

from config import get_settings
from services.firestore import init_firebase, get_db
from services.gemini import init_gemini, get_client

# Target grocery list categories
CATEGORIES = [
    "Produce",
    "Dairy & Eggs",
    "Meat & Seafood",
    "Bakery",
    "Pantry & Canned",
    "Frozen",
    "Condiments & Sauces",
    "Beverages",
    "Snacks & Cereals",
    "Household",
    "Health & Beauty",
    "Baby & Pet"
]

def slugify(text: str) -> str:
    """Convert a display name into a clean lowercase document ID slug."""
    text = text.lower().strip()
    text = re.sub(r'[^a-z0-9\s-]', '', text)
    text = re.sub(r'[\s-]+', '-', text)
    return text

def clean_json_response(text: str) -> str:
    """Strip markdown backticks or extra formatting from the response."""
    raw = text.strip()
    if raw.startswith("```json"):
        raw = raw[7:]
    if raw.startswith("```"):
        raw = raw[3:]
    if raw.endswith("```"):
        raw = raw[:-3]
    return raw.strip()

def generate_items_for_category(category: str) -> list[dict]:
    """Call Gemini to generate items for a specific category, including UK brands."""
    client = get_client()
    prompt = f"""You are a grocery database assistant.
Generate a list of up to 1000 common grocery items that strictly belong to the category '{category}'.

You MUST include generic items such as "Apples", "Bananas", "Milk", "Bread", "Eggs", "Rice", "Flour", "Sugar", "Salt", "Pepper", "Cooking Oil", etc. for the given category.

You MUST also include popular UK-centric brand name products that people regularly buy in the UK, but ONLY if they belong to this category '{category}'.

For example:
- If the category is 'Produce', do NOT include canned beans, butter, tea bags, or frozen chips. Only include fresh fruits, vegetables, salad items, and fresh herbs.
- If the category is 'Dairy & Eggs', include brands like Cathedral City cheddar, Lurpak butter, Müller yogurt, etc.
- If the category is 'Beverages', include brands like PG Tips tea, Yorkshire Tea, Ribena, Nescafe, etc.
- If the category is 'Pantry & Canned', include brands like Heinz Baked Beanz, HP Sauce, Branston Pickle, Warburtons bread, Walkers crisps, etc.
- If the category is 'Frozen', include brands like McCain chips, Birds Eye fish fingers, etc.

Return ONLY a JSON array of objects with the keys 'display_name' and 'category'. Do not include any other markdown, formatting, or commentary. E.g.:
[
  {{"display_name": "Cathedral City Mature Cheddar", "category": "{category}"}},
  {{"display_name": "Semi-Skimmed Milk", "category": "{category}"}}
]
"""
    
    print(f"Generating items for category: '{category}' using Gemini...")
    for attempt in range(3):
        try:
            response = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=[prompt]
            )
            cleaned = clean_json_response(response.text)
            items = json.loads(cleaned)
            if isinstance(items, list):
                print(f"Successfully generated {len(items)} items for '{category}'.")
                return items
            else:
                print(f"Warning: Expected list, got {type(items)}. Retrying...")
        except Exception as e:
            print(f"Error generating items (attempt {attempt + 1}/3): {e}")
            time.sleep(2)
            
    print(f"Failed to generate items for category: '{category}' after 3 attempts.")
    return []

def generate_csv_flow(csv_path: str):
    print("Generating items via Gemini...")
    try:
        init_gemini()
    except Exception as e:
        print(f"Gemini initialization failed: {e}")
        print("Please verify that your GEMINI_API_KEY is configured in backend/.env")
        sys.exit(1)

    items_to_save = []
    all_slugs = set()

    print(f"Starting seeding process for {len(CATEGORIES)} categories...")
    for category in CATEGORIES:
        raw_items = generate_items_for_category(category)
        
        category_added_count = 0
        for item in raw_items:
            display_name = item.get("display_name", "").strip()
            cat = item.get("category", category).strip()
            
            if not display_name:
                continue
                
            slug = slugify(display_name)
            if not slug or slug in all_slugs:
                continue
                
            all_slugs.add(slug)
            items_to_save.append({
                "slug": slug,
                "display_name": display_name,
                "category": cat
            })
            category_added_count += 1
            
        print(f"Prepared {category_added_count} unique items for '{category}'.")
        time.sleep(0.5)

    print(f"\nTotal prepared items: {len(items_to_save)}")
    
    # Save to CSV
    os.makedirs(os.path.dirname(csv_path), exist_ok=True)
    print(f"Writing to CSV at: {csv_path}")
    try:
        import csv
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["slug", "display_name", "category"])
            for item in items_to_save:
                writer.writerow([item["slug"], item["display_name"], item["category"]])
        print(f"CSV generated successfully at {csv_path}!")
    except Exception as e:
        print(f"Failed to write CSV: {e}")
        sys.exit(1)

def sync_firebase_flow(csv_path: str):
    if not os.path.exists(csv_path):
        print(f"Error: CSV file not found at {csv_path}. Run with --generate-csv first.")
        sys.exit(1)

    print(f"Reading CSV file from {csv_path}...")
    csv_items = {}
    import csv
    try:
        with open(csv_path, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                slug = row.get("slug", "").strip()
                display_name = row.get("display_name", "").strip()
                category = row.get("category", "").strip()
                if slug and display_name and category:
                    csv_items[slug] = {
                        "display_name": display_name,
                        "category": category
                    }
    except Exception as e:
        print(f"Failed to read CSV: {e}")
        sys.exit(1)

    print(f"Loaded {len(csv_items)} items from CSV.")

    print("Initializing Firebase...")
    try:
        init_firebase()
    except Exception as e:
        print(f"Firebase initialization failed: {e}")
        print("Please verify that your FIREBASE_SERVICE_ACCOUNT_JSON or FIREBASE_SERVICE_ACCOUNT_PATH is configured in backend/.env")
        sys.exit(1)

    db = get_db()
    
    print("Fetching existing items from Firestore collection 'common_grocery_items'...")
    existing_docs = {}
    try:
        docs = db.collection("common_grocery_items").stream()
        for doc in docs:
            d = doc.to_dict()
            existing_docs[doc.id] = {
                "display_name": d.get("display_name", ""),
                "category": d.get("category", "")
            }
    except Exception as e:
        print(f"Failed to fetch existing Firestore items: {e}")
        sys.exit(1)

    print(f"Found {len(existing_docs)} items in Firestore.")

    # Calculate diff
    to_upsert = {}
    to_delete = []

    for slug, item in csv_items.items():
        if slug not in existing_docs:
            to_upsert[slug] = item
        else:
            existing = existing_docs[slug]
            if existing["display_name"] != item["display_name"] or existing["category"] != item["category"]:
                to_upsert[slug] = item

    for slug in existing_docs.keys():
        if slug not in csv_items:
            to_delete.append(slug)

    print(f"\nDiff Summary:")
    print(f"  - Items to Add/Update: {len(to_upsert)}")
    print(f"  - Items to Delete from Firestore: {len(to_delete)}")

    if not to_upsert and not to_delete:
        print("\nFirebase is already in sync with the CSV. No changes needed.")
        return

    # Perform updates/deletes in batches of 500
    batch_size = 500
    total_ops = len(to_upsert) + len(to_delete)
    print(f"\nApplying {total_ops} operations in batches of {batch_size}...")

    all_ops = []
    for slug, item in to_upsert.items():
        all_ops.append(("set", slug, item))
    for slug in to_delete:
        all_ops.append(("delete", slug, None))

    batches = [all_ops[i:i + batch_size] for i in range(0, len(all_ops), batch_size)]

    for idx, batch in enumerate(batches):
        db_batch = db.batch()
        for op_type, slug, item in batch:
            doc_ref = db.collection("common_grocery_items").document(slug)
            if op_type == "set":
                db_batch.set(doc_ref, {
                    "name": slug,
                    "display_name": item["display_name"],
                    "category": item["category"]
                })
            elif op_type == "delete":
                db_batch.delete(doc_ref)

        try:
            db_batch.commit()
            print(f"Committed batch {idx + 1}/{len(batches)} ({len(batch)} operations).")
        except Exception as e:
            print(f"Failed to commit batch {idx + 1}: {e}")

    print("\nSync completed successfully!")

def main():
    parser = argparse.ArgumentParser(description="Manage common grocery items database.")
    parser.add_argument("--generate-csv", action="store_true", help="Generate common_grocery_items.csv using Gemini")
    parser.add_argument("--sync-firebase", action="store_true", help="Sync the local CSV file to Firestore (adds, updates, and deletes)")
    args = parser.parse_args()

    csv_path = str(get_settings().project_data_dir / "common_grocery_items.csv")

    if args.generate_csv:
        generate_csv_flow(csv_path)
    elif args.sync_firebase:
        sync_firebase_flow(csv_path)
    else:
        print("Error: Specify either --generate-csv or --sync-firebase.")
        print("Usage:")
        print("  Step 1: Generate local CSV file from Gemini API:")
        print("          python scripts/seed_common_grocery_items.py --generate-csv")
        print("  Step 2: Open Data/common_grocery_items.csv and manually edit/refine items.")
        print("  Step 3: Sync local CSV changes to Firestore:")
        print("          python scripts/seed_common_grocery_items.py --sync-firebase")
        sys.exit(1)

if __name__ == "__main__":
    main()
