import { QueryClientProvider } from "@tanstack/react-query"
import { queryClient } from "@/shared/api/queryClient"
import { LanguageProvider } from "@/shared/lib/i18n"
import { ThemeProvider, useTheme } from "@/shared/hooks/useTheme"

// Re-export for backward compatibility with existing imports (e.g. Header)
export { ThemeProvider, useTheme }

export default function AppProviders({ children }) {
  return (
    <QueryClientProvider client={queryClient}>
      <ThemeProvider>
        <LanguageProvider>{children}</LanguageProvider>
      </ThemeProvider>
    </QueryClientProvider>
  )
}
