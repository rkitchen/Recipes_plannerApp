"use client";

import React, { useState, useEffect, useRef } from "react";
import { fetchGroceryAutocomplete } from "@/lib/api";
import type { AutocompleteSuggestion } from "@/lib/types";

interface AddItemInputProps {
  onAddItem: (name: string, category?: string) => Promise<void>;
  disabled?: boolean;
}

export default function AddItemInput({ onAddItem, disabled = false }: AddItemInputProps) {
  const [query, setQuery] = useState("");
  const [suggestions, setSuggestions] = useState<AutocompleteSuggestion[]>([]);
  const [isOpen, setIsOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(-1);
  const [loading, setLoading] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  // Debounce autocomplete API call
  useEffect(() => {
    if (query.trim().length < 2) {
      setSuggestions([]);
      setIsOpen(false);
      return;
    }

    setLoading(true);
    const timeoutId = setTimeout(async () => {
      try {
        const data = await fetchGroceryAutocomplete(query);
        setSuggestions(data);
        setIsOpen(data.length > 0);
        setActiveIndex(-1); // Reset active index on new suggestions
      } catch (err) {
        console.error("Autocomplete fetch failed:", err);
      } finally {
        setLoading(false);
      }
    }, 300);

    return () => clearTimeout(timeoutId);
  }, [query]);

  // Handle click outside to close dropdown
  useEffect(() => {
    function handleClickOutside(event: MouseEvent) {
      if (containerRef.current && !containerRef.current.contains(event.target as Node)) {
        setIsOpen(false);
      }
    }
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  const handleSelect = async (suggestionName: string, category: string) => {
    setIsOpen(false);
    setQuery("");
    setSuggestions([]);
    setActiveIndex(-1);
    await onAddItem(suggestionName, category);
  };

  const handleFreeTextAdd = async () => {
    const trimmed = query.trim();
    if (!trimmed) return;
    setIsOpen(false);
    setQuery("");
    setSuggestions([]);
    setActiveIndex(-1);
    await onAddItem(trimmed);
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (!isOpen) {
      if (e.key === "Enter") {
        e.preventDefault();
        handleFreeTextAdd();
      }
      return;
    }

    switch (e.key) {
      case "ArrowDown":
        e.preventDefault();
        setActiveIndex((prev) => (prev + 1 >= suggestions.length ? 0 : prev + 1));
        break;
      case "ArrowUp":
        e.preventDefault();
        setActiveIndex((prev) => (prev <= 0 ? suggestions.length - 1 : prev - 1));
        break;
      case "Enter":
        e.preventDefault();
        if (activeIndex >= 0 && activeIndex < suggestions.length) {
          const selected = suggestions[activeIndex];
          handleSelect(selected.display_name, selected.category);
        } else {
          handleFreeTextAdd();
        }
        break;
      case "Escape":
        e.preventDefault();
        setIsOpen(false);
        inputRef.current?.blur();
        break;
      default:
        break;
    }
  };

  return (
    <div className="add-item-container" ref={containerRef} id="add-item-container">
      <div className="add-item-input-wrapper">
        <input
          ref={inputRef}
          type="text"
          className="add-item-input"
          placeholder="Add an item (e.g. Warburtons toastie, milk)..."
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onFocus={() => {
            if (suggestions.length > 0) {
              setIsOpen(true);
            }
          }}
          onKeyDown={handleKeyDown}
          disabled={disabled}
          autoComplete="off"
          id="manual-item-input"
        />
        {query.trim() && (
          <button
            type="button"
            className="add-item-clear-query"
            onClick={() => {
              setQuery("");
              setSuggestions([]);
              setIsOpen(false);
              inputRef.current?.focus();
            }}
            aria-label="Clear input"
          >
            ✕
          </button>
        )}
      </div>

      {isOpen && suggestions.length > 0 && (
        <ul className="autocomplete-dropdown" id="autocomplete-dropdown" role="listbox">
          {suggestions.map((item, index) => {
            const isActive = index === activeIndex;
            return (
              <li
                key={`${item.source}-${item.name}`}
                className={`autocomplete-item ${isActive ? "autocomplete-item--active" : ""}`}
                onClick={() => handleSelect(item.display_name, item.category)}
                role="option"
                aria-selected={isActive}
                id={`suggestion-${index}`}
              >
                <span className="autocomplete-item-icon">
                  {item.source === "history" ? "🕐" : "🏪"}
                </span>
                <span className="autocomplete-item-name">{item.display_name}</span>
                <span className="autocomplete-item-category">{item.category}</span>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
