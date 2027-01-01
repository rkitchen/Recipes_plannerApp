"use client";

/**
 * Grocery List page — generate and interact with a smart shopping list.
 * Fetches recipe UIDs from the current week's meal plan, sends to the backend
 * for AI-powered consolidation and categorisation.
 */

import { useState, useEffect, useCallback, useRef } from "react";
import { useAuth } from "@/components/AuthProvider";
import GroceryList from "@/components/GroceryList";
import {
  fetchMealPlan,
  fetchUserProfile,
  generateGroceryList,
  fetchGroceryList,
  addManualGroceryItem,
  removeManualGroceryItem,
  clearCheckedGroceryItems,
  updateGroceryChecks,
} from "@/lib/api";
import type { GroceryCategory } from "@/lib/types";
import { getTargetWeek } from "@/lib/dateUtils";

export default function GroceryPage() {
  const { user } = useAuth();
  const [categories, setCategories] = useState<GroceryCategory[]>([]);
  const [checkedItems, setCheckedItems] = useState<Set<string>>(new Set());
  const [showAll, setShowAll] = useState(false);
  const [loading, setLoading] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [initialLoading, setInitialLoading] = useState(true);
  const [error, setError] = useState("");
  const [hasPlan, setHasPlan] = useState<boolean | null>(null);
  const [isOffline, setIsOffline] = useState(false);
  const lastSyncedArrayRef = useRef<string[]>([]);

  const loadFromDb = useCallback(async () => {
    try {
      const res = await fetchGroceryList();
      setCategories(res.categories);
      setCheckedItems(new Set(res.checked_items));
      lastSyncedArrayRef.current = res.checked_items;
    } catch (err) {
      console.error("Failed to load grocery list:", err);
    }
  }, []);

  // Load grocery list from database on mount
  useEffect(() => {
    if (!user) return;
    setInitialLoading(true);
    loadFromDb().finally(() => setInitialLoading(false));

    const handleOnline = () => setIsOffline(false);
    const handleOffline = () => setIsOffline(true);
    setIsOffline(!navigator.onLine);
    window.addEventListener("online", handleOnline);
    window.addEventListener("offline", handleOffline);
    return () => {
      window.removeEventListener("online", handleOnline);
      window.removeEventListener("offline", handleOffline);
    };
  }, [user, loadFromDb]);

  // Sync checked items to backend
  useEffect(() => {
    if (initialLoading) return;
    
    const currentArray = Array.from(checkedItems).sort();
    const lastArray = [...lastSyncedArrayRef.current].sort();
    
    const isIdentical = 
      currentArray.length === lastArray.length && 
      currentArray.every((val, index) => val === lastArray[index]);
      
    if (isIdentical) return;
    
    lastSyncedArrayRef.current = currentArray;
    updateGroceryChecks(currentArray).catch((err) =>
      console.error("Failed to sync grocery checks", err)
    );
  }, [checkedItems, initialLoading]);

  // Check if current week has a plan
  useEffect(() => {
    if (!user) return;
    const weekStart = getTargetWeek();
    fetchMealPlan(weekStart)
      .then((plan) => setHasPlan(plan.plan_data.length > 0))
      .catch(() => setHasPlan(false));
  }, [user]);

  const handleRefresh = async () => {
    setRefreshing(true);
    await loadFromDb();
    setRefreshing(false);
  };

  const handleGenerate = async () => {
    if (!user) return;
    setLoading(true);
    setError("");

    try {
      const weekStart = getTargetWeek();
      const [plan, profile] = await Promise.all([
        fetchMealPlan(weekStart),
        fetchUserProfile(),
      ]);

      if (!plan.plan_data.length) {
        setError("No meal plan found for this week. Generate a plan first!");
        setLoading(false);
        return;
      }

      const recipeUids = plan.plan_data.map((d) => d.recipe_uid);
      const pantryStaples = profile.preferences.pantry_staples || "";

      const result = await generateGroceryList({
        recipe_uids: recipeUids,
        pantry_staples: pantryStaples,
      });

      setCategories(result.categories);
      setCheckedItems(new Set());
      lastSyncedArrayRef.current = [];
    } catch (e: any) {
      setError(e.message || "Failed to generate grocery list");
    } finally {
      setLoading(false);
    }
  };

  const handleAddItem = async (name: string, category?: string) => {
    try {
      const res = await addManualGroceryItem({ name, category });
      setCategories(res.categories);
      setCheckedItems(new Set(res.checked_items));
      lastSyncedArrayRef.current = res.checked_items;
    } catch (err) {
      console.error("Failed to add manual item:", err);
    }
  };

  const handleRemoveManualItem = async (name: string, category: string) => {
    try {
      const res = await removeManualGroceryItem(name, category);
      setCategories(res.categories);
      setCheckedItems(new Set(res.checked_items));
      lastSyncedArrayRef.current = res.checked_items;
    } catch (err) {
      console.error("Failed to remove manual item:", err);
    }
  };

  const handleClearChecked = async () => {
    if (checkedItems.size === 0) return;
    setRefreshing(true);
    try {
      const res = await clearCheckedGroceryItems();
      setCategories(res.categories);
      setCheckedItems(new Set(res.checked_items));
      lastSyncedArrayRef.current = res.checked_items;
    } catch (err) {
      console.error("Failed to clear checked items:", err);
    } finally {
      setRefreshing(false);
    }
  };

  const handleToggleItem = useCallback((key: string) => {
    setCheckedItems((prev) => {
      const next = new Set(prev);
      if (next.has(key)) {
        next.delete(key);
      } else {
        next.add(key);
      }
      return next;
    });
  }, []);

  const totalItemsCount = categories.reduce((sum, c) => sum + c.items.length, 0);

  if (!user) return null;

  return (
    <div className="page" id="grocery-page">
      <h1 className="page-title">🛒 Grocery List</h1>

      {isOffline && (
        <div className="offline-banner" id="offline-banner">
          📶 You&apos;re offline — showing cached data
        </div>
      )}

      {/* Actions */}
      <div className="grocery-actions">
        <div className="grocery-actions-row">
          <button
            className="btn btn--primary"
            onClick={handleGenerate}
            disabled={loading || hasPlan === false}
            id="generate-grocery-btn"
          >
            {loading ? (
              <>
                <span className="spinner" /> Generating with AI...
              </>
            ) : categories.length > 0 ? (
              "🔄 Regenerate List"
            ) : (
              "✨ Generate Grocery List"
            )}
          </button>
          
          <button
            className={`btn btn--outline ${showAll ? "btn--active" : ""}`}
            onClick={() => setShowAll(!showAll)}
            id="toggle-show-all-btn"
          >
            {showAll ? "👁️ Hide Checked" : "👁️ Show All"}
          </button>

          {checkedItems.size > 0 && (
            <button
              className="btn btn--outline btn--danger"
              onClick={handleClearChecked}
              id="clear-checked-btn"
            >
              🧹 Clear Checked
            </button>
          )}

          {categories.length > 0 && (
            <button
              className="btn btn--outline grocery-refresh-btn"
              onClick={handleRefresh}
              disabled={refreshing}
              id="refresh-grocery-btn"
              aria-label="Refresh from database"
            >
              {refreshing ? <span className="spinner" /> : "🔃"}
            </button>
          )}
        </div>
        {hasPlan === false && (
          <p className="grocery-hint">
            No meal plan for this week yet. Head to the Meals tab to plan first!
          </p>
        )}
      </div>

      {error && (
        <div className="form-error" id="grocery-error">
          {error}
        </div>
      )}

      {initialLoading ? (
        <div className="page-loading">
          <div className="spinner spinner--large" />
          <p>Loading grocery list...</p>
        </div>
      ) : (
        <>
          <GroceryList 
            categories={categories} 
            checkedItems={checkedItems}
            onToggleItem={handleToggleItem}
            showAll={showAll}
            onAddItem={handleAddItem}
            onRemoveManualItem={handleRemoveManualItem}
          />

          {totalItemsCount === 0 && !loading && (
            <div className="empty-state" id="no-grocery-state">
              <span className="empty-state-icon">🛒</span>
              <p>
                Your grocery list is empty. Add items manually above or generate a list from your meal plan.
              </p>
            </div>
          )}
        </>
      )}
    </div>
  );
}
