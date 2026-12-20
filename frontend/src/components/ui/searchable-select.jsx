import * as React from "react";
import { createPortal } from "react-dom";
import { Check, Search, X } from "lucide-react";

import { cn } from "@/lib/utils";
import {
  selectTriggerClass,
  DROPDOWN_PANEL_CLASS,
  dropdownItemClass,
} from "@/components/ui/dropdown";

// Stable id for one rendered option: lists re-render on filtering, so the
// index into the current option list is the only value that stays in sync
// with what is actually on screen.
const optionId = (listboxId, index) => `${listboxId}-option-${index}`;

const SearchableSelect = React.forwardRef(
  (
    {
      className,
      triggerClassName,
      id,
      value,
      onValueChange,
      onBlur,
      options = [],
      placeholder,
      searchPlaceholder,
      emptyText,
      clearLabel,
      searchable = true,
      disabled = false,
      "aria-label": ariaLabel,
      "aria-describedby": ariaDescribedBy,
      "aria-invalid": ariaInvalid,
      ...rest
    },
    forwardedRef,
  ) => {
    // data-* attributes (e.g. the adapter's data-select-value) belong on the
    // trigger for tests and for CSS/automation hooks; unknown props are dropped
    // so they never reach the DOM.
    const dataAttributes = Object.fromEntries(
      Object.entries(rest).filter(([key]) => key.startsWith("data-")),
    );
    const [open, setOpen] = React.useState(false);
    const [query, setQuery] = React.useState("");
    // Keyboard navigation keeps DOM focus on the trigger (or the search field)
    // and moves this virtual "active option" instead. ArrowDown/ArrowUp move it,
    // Enter selects it, and aria-activedescendant points assistive tech at it.
    const [activeIndex, setActiveIndex] = React.useState(-1);
    const [openAbove, setOpenAbove] = React.useState(false);
    // 弹层用 fixed 渲染到 body：祖先链里有 overflow:hidden 的滚动容器，
    // 绝对定位的弹层会被裁掉并且跟着内容滚走（表现为"弹窗位点不对"）。
    // 记住锚点矩形，滚动/缩放时按需重算。
    const [anchorRect, setAnchorRect] = React.useState(null);
    const rootRef = React.useRef(null);
    const triggerRef = React.useRef(null);
    const searchRef = React.useRef(null);
    const listboxRef = React.useRef(null);
    const listboxId = React.useId();

    const selected = options.find((option) => option.value === value);
    const selectedIndex = options.findIndex((option) => option.value === value);
    const normalizedQuery = query.trim().toLocaleLowerCase();
    const filteredOptions =
      searchable && normalizedQuery
        ? options.filter((option) =>
            String(option.label).toLocaleLowerCase().includes(normalizedQuery),
          )
        : options;
    const activeOption =
      activeIndex >= 0 ? filteredOptions[activeIndex] : undefined;
    const activeOptionId = activeOption
      ? optionId(listboxId, activeIndex)
      : undefined;

    const setRefs = React.useCallback(
      (node) => {
        triggerRef.current = node;
        if (typeof forwardedRef === "function") forwardedRef(node);
        else if (forwardedRef) forwardedRef.current = node;
      },
      [forwardedRef],
    );

    const popoverStyle = React.useMemo(() => {
      if (!anchorRect) return { visibility: "hidden" };
      const gap = 4;
      const style = {
        left: anchorRect.left,
        width: anchorRect.width,
        maxHeight: "min(17rem, calc(100vh - 2rem))",
      };
      if (openAbove) {
        // 向上展开：用 bottom 对齐锚点上沿，内容变高时向上去，不会把锚点顶开
        style.bottom = Math.max(window.innerHeight - anchorRect.top + gap, 0);
      } else {
        style.top = anchorRect.bottom + gap;
      }
      return style;
    }, [anchorRect, openAbove]);

    const close = React.useCallback(() => {
      setOpen(false);
      setQuery("");
      setActiveIndex(-1);
    }, []);

    // 量一次锚点并决定向上/向下展开。
    // 弹层是 fixed，坐标是**视口坐标**；滚动或窗口尺寸一变就必须重量，
    // 否则弹层会留在打开时的位置、和触发按钮脱开（就是"错位"）。
    const measureAndPlace = React.useCallback(() => {
      const rect = triggerRef.current?.getBoundingClientRect();
      if (!rect) return;
      setAnchorRect({
        top: rect.top,
        bottom: rect.bottom,
        left: rect.left,
        width: rect.width,
      });
      const spaceBelow = window.innerHeight - rect.bottom;
      const spaceAbove = rect.top;
      // 下方空间不足以放下一个紧凑面板、且上方更宽裕时向上展开。
      setOpenAbove(spaceBelow < 280 && spaceAbove > spaceBelow);
    }, []);

    const openMenu = React.useCallback(
      (position) => {
        if (disabled) return;
        measureAndPlace();
        if (position === "last") {
          setActiveIndex(Math.max(filteredOptions.length - 1, 0));
        } else if (selectedIndex >= 0) {
          setActiveIndex(selectedIndex);
        } else {
          setActiveIndex(filteredOptions.length > 0 ? 0 : -1);
        }
        setOpen(true);
      },
      [disabled, filteredOptions.length, selectedIndex, measureAndPlace],
    );

    // 打开期间跟随锚点：捕获阶段监听 scroll，才能收到 main#workbench-main
    // 这类内部滚动容器的事件（默认 scroll 不冒泡到 window）。
    React.useEffect(() => {
      if (!open) return;
      const onMove = () => measureAndPlace();
      window.addEventListener("scroll", onMove, true);
      window.addEventListener("resize", onMove);
      return () => {
        window.removeEventListener("scroll", onMove, true);
        window.removeEventListener("resize", onMove);
      };
    }, [open, measureAndPlace]);

    React.useEffect(() => {
      if (!open) return undefined;
      const onPointerDown = (event) => {
        if (!rootRef.current?.contains(event.target)) close();
      };
      const onKeyDown = (event) => {
        if (event.key === "Escape") {
          event.preventDefault();
          close();
          triggerRef.current?.focus();
        }
      };
      document.addEventListener("pointerdown", onPointerDown);
      document.addEventListener("keydown", onKeyDown);
      const focusTimer = searchable
        ? window.setTimeout(() => searchRef.current?.focus(), 0)
        : null;
      return () => {
        if (focusTimer != null) window.clearTimeout(focusTimer);
        document.removeEventListener("pointerdown", onPointerDown);
        document.removeEventListener("keydown", onKeyDown);
      };
    }, [close, open, searchable]);

    // Keep the active option inside the scrollable list when arrows walk past
    // the visible rows. jsdom has no scrollIntoView, so it stays optional.
    React.useEffect(() => {
      if (!open || activeIndex < 0) return;
      const node = listboxRef.current?.children?.[activeIndex];
      if (node && typeof node.scrollIntoView === "function") {
        node.scrollIntoView({ block: "nearest" });
      }
    }, [open, activeIndex, filteredOptions.length]);

    const selectOption = (nextValue) => {
      onValueChange?.(nextValue);
      close();
      triggerRef.current?.focus();
    };

    const moveActive = (delta) => {
      if (filteredOptions.length === 0) return;
      setActiveIndex((index) => {
        const next = (index < 0 ? 0 : index) + delta;
        return Math.min(Math.max(next, 0), filteredOptions.length - 1);
      });
    };

    const selectActive = () => {
      if (activeOption) selectOption(activeOption.value);
    };

    const handleTriggerKeyDown = (event) => {
      if (disabled) return;
      const { key } = event;
      if (!open) {
        if (
          key === "ArrowDown" ||
          key === "Enter" ||
          key === " " ||
          key === "Spacebar"
        ) {
          event.preventDefault();
          openMenu("first");
        } else if (key === "ArrowUp") {
          event.preventDefault();
          openMenu("last");
        }
        return;
      }
      // When searchable, focus moves into the search field and that input owns
      // the list navigation keys.
      if (searchable) return;
      if (key === "ArrowDown") {
        event.preventDefault();
        moveActive(1);
      } else if (key === "ArrowUp") {
        event.preventDefault();
        moveActive(-1);
      } else if (key === "Home") {
        event.preventDefault();
        setActiveIndex(filteredOptions.length > 0 ? 0 : -1);
      } else if (key === "End") {
        event.preventDefault();
        setActiveIndex(filteredOptions.length - 1);
      } else if (key === "Enter" || key === " " || key === "Spacebar") {
        event.preventDefault();
        selectActive();
      }
    };

    const handleSearchKeyDown = (event) => {
      const { key } = event;
      if (key === "ArrowDown") {
        event.preventDefault();
        moveActive(1);
      } else if (key === "ArrowUp") {
        event.preventDefault();
        moveActive(-1);
      } else if (key === "Home" || key === "End") {
        // The search field owns Home/End as text-editing keys, so the caret
        // decides who gets them: inside the query they move the caret, and at
        // the boundary the key is free to drive the list. That is the same jump
        // to the first/last entry the non-searchable trigger already offers
        // (see handleTriggerKeyDown), without repeated arrow-key navigation.
        const input = event.currentTarget;
        const atStart = input.selectionStart === 0 && input.selectionEnd === 0;
        const atEnd =
          input.selectionStart === input.value.length &&
          input.selectionEnd === input.value.length;
        if (key === "Home" ? atStart : atEnd) {
          event.preventDefault();
          setActiveIndex(
            key === "Home"
              ? filteredOptions.length > 0
                ? 0
                : -1
              : filteredOptions.length - 1,
          );
        }
      } else if (key === "Enter") {
        event.preventDefault();
        if (activeOption) selectActive();
        else if (filteredOptions.length === 1)
          selectOption(filteredOptions[0].value);
      }
    };

    return (
      <div
        ref={rootRef}
        className={cn("relative min-w-0", className)}
        onBlur={(event) => {
          // Tabbing out of the whole control closes the menu; moving focus
          // between the trigger, the search field and an option does not.
          if (!event.currentTarget.contains(event.relatedTarget)) close();
        }}
      >
        <button
          ref={setRefs}
          id={id}
          type="button"
          role="combobox"
          aria-controls={listboxId}
          aria-expanded={open}
          aria-haspopup="listbox"
          aria-activedescendant={
            open && !searchable ? activeOptionId : undefined
          }
          aria-label={ariaLabel}
          aria-describedby={ariaDescribedBy}
          aria-invalid={ariaInvalid}
          {...dataAttributes}
          disabled={disabled}
          onClick={() => (open ? close() : openMenu("first"))}
          onKeyDown={handleTriggerKeyDown}
          onBlur={onBlur}
          className={cn(
            selectTriggerClass(),
            "flex items-center justify-between gap-2 text-left",
            triggerClassName,
          )}
        >
          <span
            className={cn(
              "min-w-0 flex-1 truncate",
              !selected && "text-muted-foreground",
            )}
          >
            {selected?.label || placeholder}
          </span>
        </button>

        {open &&
          createPortal(
            <div
              className={cn(
                "searchable-select-popover fixed z-50",
                DROPDOWN_PANEL_CLASS,
              )}
              style={popoverStyle}
            >
              {searchable && (
                <div className="relative">
                  <Search
                    className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground"
                    aria-hidden="true"
                  />
                  <input
                    ref={searchRef}
                    type="search"
                    value={query}
                    onChange={(event) => {
                      setQuery(event.target.value);
                      setActiveIndex(0);
                    }}
                    onKeyDown={handleSearchKeyDown}
                    placeholder={searchPlaceholder}
                    aria-label={searchPlaceholder}
                    aria-controls={listboxId}
                    aria-activedescendant={activeOptionId}
                    aria-autocomplete="list"
                    className="h-8 w-full rounded-md border border-border bg-background py-1 pl-8 pr-7 text-xs outline-none placeholder:text-muted-foreground focus-visible:border-primary focus-visible:ring-2 focus-visible:ring-ring"
                  />
                  {query && (
                    <button
                      type="button"
                      onClick={() => {
                        setQuery("");
                        setActiveIndex(0);
                      }}
                      className="absolute right-1.5 top-1/2 flex h-5 w-5 -translate-y-1/2 items-center justify-center rounded text-muted-foreground hover:bg-muted hover:text-foreground"
                      aria-label={clearLabel}
                    >
                      <X className="h-3.5 w-3.5" />
                    </button>
                  )}
                </div>
              )}
              <div
                ref={listboxRef}
                id={listboxId}
                role="listbox"
                aria-labelledby={id}
                className={cn(
                  "searchable-select-options overflow-y-auto overscroll-contain",
                  searchable && "mt-1",
                )}
              >
                {filteredOptions.length > 0 ? (
                  filteredOptions.map((option, index) => {
                    const selectedOption = option.value === value;
                    return (
                      <button
                        key={option.value}
                        id={optionId(listboxId, index)}
                        type="button"
                        role="option"
                        aria-selected={selectedOption}
                        // Virtual focus: the trigger (or search field) keeps DOM
                        // focus, so options must not join the tab order.
                        tabIndex={-1}
                        onMouseEnter={() => setActiveIndex(index)}
                        onClick={() => selectOption(option.value)}
                        className={cn(
                          dropdownItemClass({
                            selected: selectedOption,
                            active: index === activeIndex,
                          }),
                          "min-h-8",
                        )}
                      >
                        <Check
                          className={cn(
                            "h-3.5 w-3.5 shrink-0",
                            selectedOption ? "opacity-100" : "opacity-0",
                          )}
                          aria-hidden="true"
                        />
                        <span className="min-w-0 truncate">{option.label}</span>
                      </button>
                    );
                  })
                ) : (
                  <p className="px-2 py-3 text-center text-xs text-muted-foreground">
                    {emptyText}
                  </p>
                )}
              </div>
            </div>,
            document.body,
          )}
      </div>
    );
  },
);
SearchableSelect.displayName = "SearchableSelect";

export { SearchableSelect };
