import React, { useState, useEffect, useRef } from "react";

interface Option {
  label: string;
  value: string | number;
}

interface SearchableDropdownProps {
  options: Option[];
  placeholder?: string;
  value?: string | number;
  onChange?: (value: string | number) => void;
  disabled?: boolean;
  label?: string;
  id?: string;
  error?: boolean;
  success?: boolean;
  hint?: string;
}

const SearchableDropdown: React.FC<SearchableDropdownProps> = ({
  options,
  placeholder = "Select...",
  value,
  onChange,
  label,
  id,
  disabled = false,
  error = false,
  success = false,
  hint,
}) => {
  const [isOpen, setIsOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [filteredOptions, setFilteredOptions] = useState<Option[]>(options);
  const dropdownRef = useRef<HTMLDivElement>(null);

  // Update filtered options based on query
  useEffect(() => {
    setFilteredOptions(
      options.filter((option) =>
        option.label.toLowerCase().includes(query.toLowerCase())
      )
    );
  }, [query, options]);

  // Sync query with selected value on value change
  useEffect(() => {
    const selected = options.find((opt) => opt.value === value);
    if (selected) {
      setQuery(selected.label);
    }
  }, [value, options]);

  // Close dropdown on outside click
  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (
        dropdownRef.current &&
        !dropdownRef.current.contains(e.target as Node)
      ) {
        setIsOpen(false);
      }
    };
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  // Room on the left for the search icon and on the right for the chevron, so
  // the field reads as "type to search, pick from a list" rather than a plain
  // text box.
  const inputClasses = `h-11 w-full cursor-pointer rounded-lg border pl-10 pr-10 py-2.5 text-sm focus:cursor-text shadow-theme-xs placeholder:text-gray-400 focus:outline-hidden focus:ring-3 
    ${
      disabled
        ? "text-gray-500 border-gray-300 opacity-40 bg-gray-100 cursor-not-allowed dark:bg-gray-800 dark:text-gray-400"
        : ""
    }
    ${
      error
        ? "border-error-500 focus:border-error-300 focus:ring-error-500/20 dark:text-error-400"
        : ""
    }
    ${
      success
        ? "border-success-500 focus:border-success-300 focus:ring-success-500/20 dark:text-success-400"
        : ""
    }
    ${
      !error && !success && !disabled
        ? "bg-transparent text-gray-800 border-gray-300 focus:border-brand-300 focus:ring-brand-500/20 dark:border-gray-700 dark:text-white/90"
        : ""
    } dark:bg-gray-900`;

  return (
    <div className="relative w-full" ref={dropdownRef}>
      {label && (
        <label
          htmlFor={id}
          className="mb-1 flex items-center gap-2 text-sm font-medium text-gray-700 dark:text-gray-300"
        >
          <span>{label}</span>
          {!disabled && (
            <span className="inline-flex items-center gap-1 rounded-full bg-brand-50 px-2 py-0.5 text-[10px] font-medium uppercase tracking-wide text-brand-600 dark:bg-brand-500/15 dark:text-brand-400">
              <svg className="size-3" viewBox="0 0 20 20" fill="none" aria-hidden="true">
                <path d="M9 15.5a6.5 6.5 0 1 0 0-13 6.5 6.5 0 0 0 0 13ZM17.5 17.5l-3.9-3.9" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
              Searchable
            </span>
          )}
        </label>
      )}
      <div className="relative">
        {/* Search icon: the field can be typed into to filter the list. */}
        <span className="pointer-events-none absolute inset-y-0 left-0 flex items-center pl-3.5 text-gray-400 dark:text-gray-500">
          <svg className="size-4" viewBox="0 0 20 20" fill="none" aria-hidden="true">
            <path d="M9 15.5a6.5 6.5 0 1 0 0-13 6.5 6.5 0 0 0 0 13ZM17.5 17.5l-3.9-3.9" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </span>
        <input
          type="text"
          id={id}
          className={inputClasses}
          placeholder={placeholder}
          title={disabled ? undefined : "Type to search, then pick from the list"}
          autoComplete="off"
          role="combobox"
          aria-expanded={isOpen}
          aria-autocomplete="list"
          value={query}
          onChange={(e) => {
            setQuery(e.target.value);
            setIsOpen(true);
          }}
          onClick={() => setIsOpen(true)}
          disabled={disabled}
        />
        {/* Chevron: there is a list to choose from. Clicks pass through to the input. */}
        <span className="pointer-events-none absolute inset-y-0 right-0 flex items-center pr-3.5 text-gray-500 dark:text-gray-400">
          <svg
            className={`size-4 transition-transform duration-200 ${isOpen ? "rotate-180" : ""}`}
            viewBox="0 0 20 20"
            fill="none"
            aria-hidden="true"
          >
            <path d="m5 7.5 5 5 5-5" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </span>
      </div>

      {isOpen && filteredOptions.length > 0 && (
        <ul
          role="listbox"
          className="absolute z-10 mt-1 w-full max-h-52 overflow-auto rounded-lg border border-gray-200 bg-white py-1 shadow-lg dark:border-gray-700 dark:bg-gray-800"
        >
          {filteredOptions.map((option) => {
            const selected = option.value === value;
            return (
              <li
                key={option.value}
                role="option"
                aria-selected={selected}
                className={`flex cursor-pointer items-center justify-between gap-2 px-4 py-2 text-sm hover:bg-gray-100 dark:hover:bg-gray-700 ${
                  selected
                    ? "bg-brand-50 font-medium text-brand-600 dark:bg-brand-500/15 dark:text-brand-400"
                    : "text-gray-700 dark:text-white"
                }`}
                onClick={() => {
                  onChange?.(option.value);
                  setIsOpen(false);
                }}
              >
                <span>{option.label}</span>
                {selected && (
                  <svg className="size-4 shrink-0" viewBox="0 0 20 20" fill="none" aria-hidden="true">
                    <path d="m4.5 10.5 3.5 3.5 7.5-8" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
                  </svg>
                )}
              </li>
            );
          })}
        </ul>
      )}

      {/* Typed something that matches nothing: say so rather than show nothing. */}
      {isOpen && query.trim() !== "" && filteredOptions.length === 0 && options.length > 0 && (
        <div className="absolute z-10 mt-1 w-full rounded-lg border border-gray-200 bg-white px-4 py-3 text-sm text-gray-500 shadow-lg dark:border-gray-700 dark:bg-gray-800 dark:text-gray-400">
          No matches for "{query}"
        </div>
      )}

      {hint && (
        <p
          className={`mt-1.5 text-xs ${
            error
              ? "text-error-500"
              : success
              ? "text-success-500"
              : "text-gray-500"
          }`}
        >
          {hint}
        </p>
      )}
    </div>
  );
};

export default SearchableDropdown;
