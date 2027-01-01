"""
Firestore service — all database reads/writes.
Ported from the Streamlit db.py, with no Streamlit dependencies.
"""

import firebase_admin
from firebase_admin import credentials, firestore
from config import get_settings
import re

_db = None
_common_items_cache = None


def init_firebase() -> None:
    """Initialise Firebase Admin SDK. Call once at app startup."""
    global _db
    if not firebase_admin._apps:
        settings = get_settings()
        cred = credentials.Certificate(settings.firebase_credentials)
        firebase_admin.initialize_app(cred)
    _db = firestore.client()


def get_db() -> firestore.Client:
    if _db is None:
        init_firebase()
    return _db


# ── Recipes ──────────────────────────────────────────────────────────────

def get_recipes() -> list[dict]:
    """Return all recipes (slim projection, no photo_data)."""
    db = get_db()
    fields = [
        "uid", "name", "ingredients", "nutritional_info",
        "prep_time", "cook_time", "source_url",
    ]
    docs = db.collection("recipes").select(fields).stream()
    recipes = []
    for doc in docs:
        r = doc.to_dict()
        if not r:
            continue
        recipes.append({
            "uid": r.get("uid", doc.id),
            "name": r.get("name", "Unknown"),
            "ingredients": r.get("ingredients", ""),
            "prep_time": str(r.get("prep_time", "")),
            "cook_time": str(r.get("cook_time", "")),
            "source_url": r.get("source_url", ""),
        })
    return recipes


def get_recipe_image(uid: str) -> str | None:
    """Return base64 photo_data for a single recipe, or None."""
    db = get_db()
    try:
        doc = db.collection("recipes").document(uid).get(
            field_paths=["photo_data"]
        )
        if doc.exists:
            return doc.to_dict().get("photo_data") or None
    except Exception:
        pass
    return None


def get_recipe_detail(uid: str) -> dict | None:
    """Return full recipe details for a single recipe, or None."""
    db = get_db()
    try:
        doc = db.collection("recipes").document(uid).get()
        if doc.exists:
            r = doc.to_dict()
            categories = r.get("categories", [])
            if isinstance(categories, str):
                categories = [c.strip() for c in categories.split(",") if c.strip()]
            return {
                "uid": r.get("uid", uid),
                "name": r.get("name", "Unknown"),
                "prep_time": str(r.get("prep_time", "")),
                "cook_time": str(r.get("cook_time", "")),
                "source_url": r.get("source_url", ""),
                "ingredients": r.get("ingredients", ""),
                "directions": r.get("directions", ""),
                "servings": str(r.get("servings", "")),
                "nutritional_info": r.get("nutritional_info", ""),
                "notes": r.get("notes", ""),
                "categories": categories,
                "photo_data": r.get("photo_data"),
            }
    except Exception:
        pass
    return None


def get_recipe_ingredients_batch(uids: list[str]) -> list[str]:
    """Fetch ingredient strings for a batch of recipe UIDs."""
    db = get_db()
    ingredients = []
    for uid in uids:
        try:
            doc = db.collection("recipes").document(uid).get(
                field_paths=["ingredients", "name"]
            )
            if doc.exists:
                d = doc.to_dict()
                ing = d.get("ingredients", "")
                if ing:
                    name = d.get("name", uid)
                    ingredients.append(f"--- {name} ---\n{ing}")
        except Exception:
            continue
    return ingredients


# ── Meal Plans ───────────────────────────────────────────────────────────

def get_meal_plan(user_id: str, week_start: str) -> tuple[str | None, list, str]:
    """Returns (document_id, plan_data_list, inventory_string)."""
    db = get_db()
    try:
        docs = (
            db.collection("meal_plans")
            .where(filter=firestore.FieldFilter("user_id", "==", user_id))
            .where(filter=firestore.FieldFilter("week_start", "==", week_start))
            .limit(1)
            .stream()
        )
        for doc in docs:
            d = doc.to_dict()
            return doc.id, d.get("plan_data", []), d.get("inventory", "")
    except Exception:
        pass
    return None, [], ""


def save_meal_plan(
    user_id: str, week_start: str, inventory: str, plan_data: list
) -> str:
    """Create a new meal plan document. Returns the new document ID."""
    db = get_db()
    _, ref = db.collection("meal_plans").add({
        "user_id": user_id,
        "datestamp": firestore.SERVER_TIMESTAMP,
        "week_start": week_start,
        "inventory": inventory,
        "plan_data": plan_data,
    })
    return ref.id


def update_meal_plan(doc_id: str, new_plan_data: list) -> None:
    """Overwrite plan_data for an existing meal plan."""
    db = get_db()
    db.collection("meal_plans").document(doc_id).update({
        "plan_data": new_plan_data,
        "datestamp": firestore.SERVER_TIMESTAMP,
    })


# ── Grocery Lists ────────────────────────────────────────────────────────

def slugify(text: str) -> str:
    """Convert a display name into a clean lowercase document ID slug."""
    text = text.lower().strip()
    text = re.sub(r'[^a-z0-9\s-]', '', text)
    text = re.sub(r'[\s-]+', '-', text)
    return text


def _merge_manual_items(categories: list, manual_items: list, checked_items: list) -> list:
    """Helper to merge manual items into categories for display."""
    merged_categories = []
    cat_by_name = {}
    
    # Process existing categories
    for cat in categories:
        cat_name = cat.get("name", "")
        items_list = []
        for item in cat.get("items", []):
            item_name = item.get("name", "")
            items_list.append({
                "name": item_name,
                "quantity": item.get("quantity", ""),
                "checked": f"{cat_name}::{item_name}" in checked_items,
                "is_manual": item.get("is_manual", False)
            })
        
        cat_copy = {
            "name": cat_name,
            "items": items_list
        }
        merged_categories.append(cat_copy)
        cat_by_name[cat_name] = cat_copy

    # Process manual items
    for m_item in manual_items:
        m_name = m_item.get("name", "")
        m_cat = m_item.get("category", "Other") or "Other"
        
        if m_cat not in cat_by_name:
            new_cat = {"name": m_cat, "items": []}
            merged_categories.append(new_cat)
            cat_by_name[m_cat] = new_cat
            
        # Check if the manual item is already in the category to prevent duplicate render
        existing_names = {item["name"] for item in cat_by_name[m_cat]["items"]}
        if m_name not in existing_names:
            cat_by_name[m_cat]["items"].append({
                "name": m_name,
                "quantity": "",
                "checked": f"{m_cat}::{m_name}" in checked_items,
                "is_manual": True
            })
            
    return merged_categories


def get_grocery_list(user_id: str) -> tuple[list, list]:
    """Returns (categories, checked_items)."""
    db = get_db()
    if not user_id:
        return [], []
    try:
        doc = db.collection("grocery_lists").document(user_id).get()
        if doc.exists:
            d = doc.to_dict()
            categories = d.get("categories", [])
            checked_items = d.get("checked_items", [])
            manual_items = d.get("manual_items", [])
            merged = _merge_manual_items(categories, manual_items, checked_items)
            return merged, checked_items
    except Exception as e:
        print(f"Error in get_grocery_list: {e}")
    return [], []


def save_grocery_list(user_id: str, categories: list) -> None:
    """Completely replace the active grocery list and clear checked items, preserving manual_items."""
    db = get_db()
    if not user_id:
        return
    try:
        doc_ref = db.collection("grocery_lists").document(user_id)
        doc = doc_ref.get(field_paths=["manual_items"])
        manual_items = []
        if doc.exists:
            manual_items = doc.to_dict().get("manual_items", [])
            
        doc_ref.set({
            "categories": categories,
            "checked_items": [],
            "manual_items": manual_items,
            "datestamp": firestore.SERVER_TIMESTAMP,
        })
    except Exception as e:
        print(f"Error in save_grocery_list: {e}")


def update_grocery_list_checks(user_id: str, checked_items: list) -> None:
    """Update only the checked items array."""
    db = get_db()
    if not user_id:
        return
    db.collection("grocery_lists").document(user_id).set({
        "checked_items": checked_items,
        "datestamp": firestore.SERVER_TIMESTAMP,
    }, merge=True)


def get_common_grocery_items_cached() -> list[dict]:
    """Fetch all common grocery items and cache them in memory."""
    global _common_items_cache
    if _common_items_cache is not None:
        return _common_items_cache

    db = get_db()
    try:
        docs = db.collection("common_grocery_items").stream()
        cache = []
        for doc in docs:
            d = doc.to_dict()
            if d:
                cache.append({
                    "name": d.get("name", doc.id),
                    "display_name": d.get("display_name", ""),
                    "category": d.get("category", "Other")
                })
        _common_items_cache = cache
        print(f"Cached {len(cache)} common grocery items.")
        return _common_items_cache
    except Exception as e:
        print(f"Failed to fetch common grocery items: {e}")
        return []


def search_grocery_autocomplete(user_id: str, query: str, limit: int = 10) -> list[dict]:
    """
    Search for autocomplete suggestions from the user's history and common items.
    Performs case-insensitive word boundary matching in Python.
    """
    query = query.lower().strip()
    if not query:
        return []

    db = get_db()
    
    # 1. Fetch user history (usually small, cap at 200)
    history_items = []
    if user_id:
        try:
            docs = (
                db.collection("users")
                .document(user_id)
                .collection("grocery_history")
                .stream()
            )
            for doc in docs:
                d = doc.to_dict()
                if d:
                    history_items.append({
                        "name": d.get("name", doc.id),
                        "display_name": d.get("display_name", ""),
                        "category": d.get("category", "Other"),
                        "use_count": d.get("use_count", 0),
                        "source": "history"
                    })
        except Exception as e:
            print(f"Failed to fetch user history for autocomplete: {e}")

    # 2. Get common items from cache
    common_items = get_common_grocery_items_cached()

    # Helper function to check if query matches any word boundary
    def matches_query(item_name: str) -> bool:
        name_lower = item_name.lower()
        # Word boundary matching (e.g. "milk" matches "Semi-skimmed Milk" or "Whole Milk")
        words = re.split(r'[^a-zA-Z0-9]', name_lower)
        return any(word.startswith(query) for word in words if word)

    # Filter history items
    matching_history = [item for item in history_items if matches_query(item["display_name"])]
    # Sort history by use_count desc
    matching_history.sort(key=lambda x: x["use_count"], reverse=True)

    # Filter common items
    matching_common = []
    # Deduplicate common items against history items (by normalized name)
    history_names = {item["name"] for item in matching_history}
    
    for item in common_items:
        if item["name"] not in history_names and matches_query(item["display_name"]):
            item_copy = item.copy()
            item_copy["source"] = "common"
            matching_common.append(item_copy)
            
    # Sort common items alphabetically
    matching_common.sort(key=lambda x: x["display_name"].lower())

    # Merge results: history first, then common
    results = matching_history + matching_common
    return results[:limit]


def add_manual_grocery_item(user_id: str, name: str, category: str) -> None:
    """Add a manual item to the user's grocery list."""
    db = get_db()
    if not user_id:
        return
        
    doc_ref = db.collection("grocery_lists").document(user_id)
    doc = doc_ref.get()
    if not doc.exists:
        doc_ref.set({
            "categories": [],
            "checked_items": [],
            "manual_items": [],
            "datestamp": firestore.SERVER_TIMESTAMP,
        })
        
    doc_ref.update({
        "manual_items": firestore.ArrayUnion([{"name": name, "category": category}])
    })


def remove_manual_grocery_item(user_id: str, name: str, category: str) -> None:
    """Remove a manual item from the user's grocery list."""
    db = get_db()
    if not user_id:
        return
        
    doc_ref = db.collection("grocery_lists").document(user_id)
    doc_ref.update({
        "manual_items": firestore.ArrayRemove([{"name": name, "category": category}])
    })


def clear_checked_grocery_items(user_id: str) -> None:
    """Permanently delete checked items from categories and manual_items, then reset checked_items."""
    db = get_db()
    if not user_id:
        return
        
    doc_ref = db.collection("grocery_lists").document(user_id)
    doc = doc_ref.get()
    if not doc.exists:
        return
        
    d = doc.to_dict()
    categories = d.get("categories", [])
    manual_items = d.get("manual_items", [])
    checked_items = d.get("checked_items", [])
    
    if not checked_items:
        return
        
    checked_set = set(checked_items)
    
    # 1. Filter out checked items from AI categories
    new_categories = []
    for cat in categories:
        cat_name = cat.get("name", "")
        new_items = []
        for item in cat.get("items", []):
            item_name = item.get("name", "")
            key = f"{cat_name}::{item_name}"
            if key not in checked_set:
                new_items.append(item)
        if new_items:
            new_categories.append({
                "name": cat_name,
                "items": new_items
            })
            
    # 2. Filter out checked items from manual_items
    new_manual_items = []
    for item in manual_items:
        item_name = item.get("name", "")
        item_cat = item.get("category", "Other")
        key = f"{item_cat}::{item_name}"
        if key not in checked_set:
            new_manual_items.append(item)
            
    # 3. Update the document
    doc_ref.set({
        "categories": new_categories,
        "manual_items": new_manual_items,
        "checked_items": [],
        "datestamp": firestore.SERVER_TIMESTAMP
    }, merge=True)


def upsert_grocery_history(user_id: str, name: str, display_name: str, category: str) -> None:
    """Create or update the user's personal grocery history."""
    db = get_db()
    if not user_id:
        return
        
    slug = slugify(name)
    doc_ref = (
        db.collection("users")
        .document(user_id)
        .collection("grocery_history")
        .document(slug)
    )
    
    doc = doc_ref.get()
    if doc.exists:
        d = doc.to_dict()
        doc_ref.update({
            "display_name": display_name,
            "category": category,
            "last_used": firestore.SERVER_TIMESTAMP,
            "use_count": d.get("use_count", 0) + 1
        })
    else:
        doc_ref.set({
            "name": slug,
            "display_name": display_name,
            "category": category,
            "last_used": firestore.SERVER_TIMESTAMP,
            "use_count": 1
        })


# ── Users ────────────────────────────────────────────────────────────────

def get_user_profile(user_id: str) -> dict:
    """Fetch a user's profile (liked/disliked recipes + preferences)."""
    db = get_db()
    empty = {"liked": [], "disliked": [], "preferences": {}}
    if not user_id:
        return empty
    try:
        doc_ref = db.collection("users").document(user_id)
        doc = doc_ref.get()
        if doc.exists:
            d = doc.to_dict()
            return {
                "liked": d.get("liked_recipes", []),
                "disliked": d.get("disliked_recipes", []),
                "preferences": d.get("preferences", {}),
            }
        else:
            # Auto-provision new user on first fetch
            from firebase_admin import auth
            try:
                user_record = auth.get_user(user_id)
                email = user_record.email
            except Exception as e:
                print(f"Failed to fetch user email from auth: {e}")
                email = "unknown"
            
            print(f"Auto-provisioning user document for {user_id} with email {email}")
            doc_ref.set({
                "email": email,
                "liked_recipes": [],
                "disliked_recipes": [],
                "preferences": {}
            })
            return empty
    except Exception as e:
        print(f"CRITICAL ERROR in get_user_profile: {e}")
        import traceback
        traceback.print_exc()
        return empty


def save_user_preferences(user_id: str, prefs: dict) -> None:
    db = get_db()
    if not user_id:
        return
    db.collection("users").document(user_id).set(
        {"preferences": prefs}, merge=True
    )


def update_recipe_rating(user_id: str, recipe_uid: str, rating_type: str) -> None:
    db = get_db()
    if not user_id:
        return
    ref = db.collection("users").document(user_id)
    ArrayUnion = firestore.ArrayUnion
    ArrayRemove = firestore.ArrayRemove

    if rating_type == "like":
        ref.set({
            "liked_recipes": ArrayUnion([recipe_uid]),
            "disliked_recipes": ArrayRemove([recipe_uid]),
        }, merge=True)
    elif rating_type == "dislike":
        ref.set({
            "disliked_recipes": ArrayUnion([recipe_uid]),
            "liked_recipes": ArrayRemove([recipe_uid]),
        }, merge=True)
    elif rating_type == "remove_like":
        ref.set({"liked_recipes": ArrayRemove([recipe_uid])}, merge=True)
    elif rating_type == "remove_dislike":
        ref.set({"disliked_recipes": ArrayRemove([recipe_uid])}, merge=True)
