"use client";

/**
 * GroceryList — Paprika-style interactive grocery checklist.
 * 
 * Key features:
 * - Items grouped by supermarket aisle category
 * - Autocomplete manual add input embedded at the top
 * - Filter unchecked items by default, show checked if showAll is true
 * - Delete manual items using ✕ button
 */

import { useState, useCallback } from "react";
import type { GroceryCategory, GroceryItem } from "@/lib/types";
import AddItemInput from "./AddItemInput";

interface GroceryListProps {
  categories: GroceryCategory[];
  checkedItems: Set<string>;
  onToggleItem: (key: string) => void;
  showAll: boolean;
  onAddItem: (name: string, category?: string) => Promise<void>;
  onRemoveManualItem: (name: string, category: string) => Promise<void>;
}

const AISLE_ICONS: Record<string, string> = {
  "Produce": "🥬",
  "Dairy & Eggs": "🥛",
  "Meat & Seafood": "🥩",
  "Bakery": "🍞",
  "Pantry & Canned": "🥫",
  "Frozen": "🧊",
  "Condiments & Sauces": "🫙",
  "Beverages": "🥤",
  "Snacks & Cereals": "🍿",
  "Household": "🧹",
  "Health & Beauty": "🧼",
  "Baby & Pet": "🐾",
  "Other": "📦",
};

export default function GroceryList({
  categories,
  checkedItems,
  onToggleItem,
  showAll,
  onAddItem,
  onRemoveManualItem,
}: GroceryListProps) {
  const [collapsedCategories, setCollapsedCategories] = useState<Set<string>>(new Set());

  // Generate a unique key for each item
  const itemKey = (categoryName: string, itemName: string) =>
    `${categoryName}::${itemName}`;

  // Toggle category collapse
  const toggleCategory = useCallback((name: string) => {
    setCollapsedCategories((prev) => {
      const next = new Set(prev);
      if (next.has(name)) {
        next.delete(name);
      } else {
        next.add(name);
      }
      return next;
    });
  }, []);

  // Count totals (based on the entire list)
  const totalItems = categories.reduce((sum, c) => sum + c.items.length, 0);
  const checkedCount = categories.reduce(
    (sum, c) =>
      sum +
      c.items.filter((item) => checkedItems.has(itemKey(c.name, item.name)))
        .length,
    0
  );

  return (
    <div className="grocery-list" id="grocery-list">
      {/* Autocomplete Input */}
      <AddItemInput onAddItem={onAddItem} />

      {/* Progress bar */}
      {totalItems > 0 && (
        <div className="grocery-progress" id="grocery-progress">
          <div className="grocery-progress-bar">
            <div
              className="grocery-progress-fill"
              style={{ width: `${(checkedCount / totalItems) * 100}%` }}
            />
          </div>
          <span className="grocery-progress-text">
            {checkedCount} of {totalItems} items completed
          </span>
        </div>
      )}

      {/* Category sections */}
      {categories.map((category) => {
        const isCollapsed = collapsedCategories.has(category.name);
        
        // Filter items based on checked state and showAll prop
        const itemsToProcess = category.items.filter((item) => {
          const key = itemKey(category.name, item.name);
          const isChecked = checkedItems.has(key);
          return showAll || !isChecked;
        });

        if (itemsToProcess.length === 0) {
          return null; // Don't render empty categories in current view
        }

        const catCheckedCount = category.items.filter((item) =>
          checkedItems.has(itemKey(category.name, item.name))
        ).length;

        // Sort: unchecked first, checked at bottom
        const sortedItems = [...itemsToProcess].sort((a, b) => {
          const aChecked = checkedItems.has(itemKey(category.name, a.name)) ? 1 : 0;
          const bChecked = checkedItems.has(itemKey(category.name, b.name)) ? 1 : 0;
          return aChecked - bChecked;
        });

        return (
          <div 
            className="grocery-category" 
            key={category.name} 
            id={`category-${category.name.replace(/\s+/g, "-").toLowerCase()}`}
          >
            <button
              className="grocery-category-header"
              onClick={() => toggleCategory(category.name)}
              aria-expanded={!isCollapsed}
            >
              <span className="grocery-category-icon">
                {AISLE_ICONS[category.name] || "📦"}
              </span>
              <span className="grocery-category-name">{category.name}</span>
              <span className="grocery-category-badge">
                {catCheckedCount}/{category.items.length}
              </span>
              <span className={`grocery-category-chevron ${isCollapsed ? "" : "grocery-category-chevron--open"}`}>
                ›
              </span>
            </button>

            {!isCollapsed && (
              <ul className="grocery-items">
                {sortedItems.map((item) => {
                  const key = itemKey(category.name, item.name);
                  const isChecked = checkedItems.has(key);

                  return (
                    <li
                      key={key}
                      className={`grocery-item ${isChecked ? "grocery-item--checked" : ""} ${
                        item.is_manual ? "grocery-item--manual" : ""
                      }`}
                      onClick={() => onToggleItem(key)}
                      role="checkbox"
                      aria-checked={isChecked}
                      id={`item-${key.replace(/[^a-zA-Z0-9]/g, "-")}`}
                    >
                      <span className={`grocery-checkbox ${isChecked ? "grocery-checkbox--checked" : ""}`}>
                        {isChecked ? "✓" : ""}
                      </span>
                      <span className="grocery-item-name">
                        {item.name}
                        {item.is_manual && <span className="manual-item-badge">Manual</span>}
                      </span>
                      {item.quantity && !item.is_manual && (
                        <span className="grocery-item-qty">{item.quantity}</span>
                      )}
                      {item.is_manual && (
                        <button
                          type="button"
                          className="manual-item-delete"
                          onClick={(e) => {
                            e.stopPropagation(); // Prevent check toggling when deleting
                            onRemoveManualItem(item.name, category.name);
                          }}
                          aria-label={`Delete manual item ${item.name}`}
                        >
                          ✕
                        </button>
                      )}
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
        );
      })}
    </div>
  );
}
