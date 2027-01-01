"""
Grocery list router — generate a smart, categorised shopping list.
"""

from fastapi import APIRouter, Depends, HTTPException
from middleware.auth import get_current_user
from models import (
    GroceryListRequest, GroceryListResponse, GroceryCategory, GroceryItem,
    GroceryListStateResponse, GroceryListSyncRequest,
    AddManualItemRequest, RemoveManualItemRequest, AutocompleteResponse, AutocompleteSuggestion
)
from services.firestore import (
    get_recipe_ingredients_batch,
    save_grocery_list,
    get_grocery_list,
    update_grocery_list_checks,
    add_manual_grocery_item,
    remove_manual_grocery_item,
    clear_checked_grocery_items,
    search_grocery_autocomplete,
    upsert_grocery_history
)
from services.grocery_ai import generate_grocery_list
from services.gemini import categorize_item_with_gemini

router = APIRouter(prefix="/api/grocery-list", tags=["grocery"])


@router.post("", response_model=GroceryListResponse)
async def create_grocery_list(
    req: GroceryListRequest,
    user_uid: str = Depends(get_current_user),
):
    """
    Generate a smart grocery list from a set of recipe UIDs.
    
    1. Fetches ingredient strings from Firestore for each recipe UID
    2. Sends them to Gemini along with the user's pantry staples
    3. Returns a consolidated, categorised shopping list
    """
    if not req.recipe_uids:
        raise HTTPException(400, "At least one recipe_uid is required")

    # Fetch raw ingredients from Firestore
    ingredient_blocks = get_recipe_ingredients_batch(req.recipe_uids)

    if not ingredient_blocks:
        raise HTTPException(
            404,
            "No ingredients found for the provided recipe UIDs",
        )

    try:
        result = generate_grocery_list(ingredient_blocks, req.pantry_staples)
    except Exception as e:
        raise HTTPException(500, f"AI grocery list generation failed: {e}")

    # Validate / coerce into response model
    categories = []
    for cat in result.get("categories", []):
        items = [
            GroceryItem(
                name=item.get("name", ""),
                quantity=item.get("quantity", ""),
                checked=False,
            )
            for item in cat.get("items", [])
        ]
        if items:
            categories.append(GroceryCategory(name=cat.get("name", "Other"), items=items))

    # Save to Firestore (clears any existing checked_items)
    save_grocery_list(user_uid, [c.model_dump() for c in categories])

    return GroceryListResponse(categories=categories)

@router.get("", response_model=GroceryListStateResponse)
async def fetch_grocery_list(user_uid: str = Depends(get_current_user)):
    """Fetch the user's active grocery list and checked state."""
    categories, checked_items = get_grocery_list(user_uid)
    return GroceryListStateResponse(
        categories=categories,
        checked_items=checked_items
    )

@router.put("/checks")
async def sync_grocery_checks(
    req: GroceryListSyncRequest,
    user_uid: str = Depends(get_current_user)
):
    """Update the checked items array for the active grocery list."""
    update_grocery_list_checks(user_uid, req.checked_items)
    return {"success": True}


@router.post("/items", response_model=GroceryListStateResponse)
async def add_item(
    req: AddManualItemRequest,
    user_uid: str = Depends(get_current_user)
):
    """Add a manual item to the grocery list and update user history."""
    name = req.name.strip()
    if not name:
        raise HTTPException(400, "Item name is required")
        
    category = req.category.strip()
    if not category:
        category = categorize_item_with_gemini(name)
        
    add_manual_grocery_item(user_uid, name, category)
    upsert_grocery_history(user_uid, name, name, category)
    
    categories, checked_items = get_grocery_list(user_uid)
    return GroceryListStateResponse(categories=categories, checked_items=checked_items)


@router.delete("/items", response_model=GroceryListStateResponse)
async def remove_item(
    req: RemoveManualItemRequest,
    user_uid: str = Depends(get_current_user)
):
    """Remove a manual item from the grocery list."""
    remove_manual_grocery_item(user_uid, req.name, req.category)
    categories, checked_items = get_grocery_list(user_uid)
    return GroceryListStateResponse(categories=categories, checked_items=checked_items)


@router.post("/clear-checked", response_model=GroceryListStateResponse)
async def clear_checked(
    user_uid: str = Depends(get_current_user)
):
    """Permanently delete checked items from categories and manual_items."""
    clear_checked_grocery_items(user_uid)
    categories, checked_items = get_grocery_list(user_uid)
    return GroceryListStateResponse(categories=categories, checked_items=checked_items)


@router.get("/autocomplete", response_model=AutocompleteResponse)
async def autocomplete(
    q: str = "",
    user_uid: str = Depends(get_current_user)
):
    """Get autocomplete suggestions based on query."""
    suggestions = search_grocery_autocomplete(user_uid, q, limit=10)
    mapped = [
        AutocompleteSuggestion(
            name=s["name"],
            display_name=s["display_name"],
            category=s["category"],
            source=s["source"]
        )
        for s in suggestions
    ]
    return AutocompleteResponse(suggestions=mapped)
