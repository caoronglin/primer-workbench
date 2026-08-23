# Frontend Architecture

## Feature-First Structure

```
src/
├── app/              # App shell (providers, navigation, routing)
├── features/         # Feature modules (one per business domain)
│   ├── primer-design/
│   ├── genome/
│   ├── thermo/
│   ├── specificity/
│   ├── batch/
│   ├── presets/
│   └── results/
└── shared/           # Cross-cutting concerns
    ├── api/          # API client, Query Client, hooks
    ├── components/   # Reusable UI components
    ├── hooks/        # Shared React hooks
    ├── lib/          # Utilities (i18n, values, seq utils)
    └── styles/       # Theme + global CSS
```

## State Management

| State Type | Tool | Pattern |
|-----------|------|---------|
| Server state | TanStack Query | `useQuery`/`useMutation` with caching, deduplication |
| Form state | React Hook Form (planned) or local useState | Per-form state, not lifted to App |
| UI state | React useState/useReducer | Local to feature components |
| Persistent state | localStorage/IndexedDB (idb-keyval) | Debounced writes, versioned schema |
| Job progress | EventSource via `useJobEvents` hook | SSE subscriptions |

## API Client

`shared/api/client.js`:
- Unified fetch wrapper with JSON parsing
- X-Request-ID tracking
- AbortController support
- Error normalization (reads `error.message` from problem+json)
- Upload progress via XHR for large files

## Internationalization

`shared/lib/i18n.jsx`:
- React Context with zh/en
- Auto-detects browser language
- Persists choice to localStorage
- `useT()` hook returns translation function
- All UI strings keyed by dot notation (e.g., `nav.primer-design`)

## Theme System

`shared/styles/theme.css`:
- CSS custom properties for colors, radii, spacing
- Tailwind v4 `@theme inline` maps variables to Tailwind tokens
- Light (default) and dark (`.dark` class on <html>) modes
- System preference detection + manual toggle
- Professional laboratory color palette (greens, neutrals) — no purple/blue AI template look

## Performance Rules

1. **Code splitting**: `React.lazy` for feature pages; Vite `manualChunks` for vendor splitting
2. **Large lists**: `@tanstack/react-virtual` for CDS/results tables
3. **Form performance**: `react-hook-form` for parameter workbench (avoids full-page re-renders)
4. **Search filtering**: `useDeferredValue` for parameter search
5. **Tab transitions**: `startTransition` for non-urgent view switches
6. **Debounced saves**: Local storage writes debounced with flush on pagehide
7. **Request cancellation**: All API calls support AbortSignal; stale responses ignored
8. **Asset caching**: Hashed filenames served with `immutable` cache headers; index.html with `no-cache`
