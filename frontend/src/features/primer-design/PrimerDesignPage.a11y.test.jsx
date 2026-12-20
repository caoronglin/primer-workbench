// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest"
import { cleanup, render } from "@testing-library/react"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { LanguageProvider } from "@/shared/lib/i18n"
import PrimerDesignPage from "./PrimerDesignPage"
import { findA11yViolations } from "@/test-utils/a11y"

vi.mock("@/shared/api/hooks", () => ({
  useDesignPrimers: () => ({ mutateAsync: vi.fn(), mutate: vi.fn(), isPending: false, isError: false, error: null, data: null }),
  useLocalPairSpecificity: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useGenomes: () => ({ data: [] }),
  useGenome: () => ({ data: undefined }),
  useGenomeRegion: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useGenomeRegionWindow: () => ({ data: undefined, isLoading: false }),
  useGenomeFeatures: () => ({ data: undefined, isLoading: false }),
  useGenomeFeatureTypes: () => ({ data: undefined, isLoading: false }),
  useUploadGenome: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useUploadGenomeSupportingFiles: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useDeleteGenome: () => ({ mutateAsync: vi.fn(), isPending: false }),
  useJob: () => ({ data: undefined }),
  useSaveTemplate: () => ({ mutateAsync: vi.fn(), isPending: false }),
}))

describe("design page accessibility", () => {
  afterEach(() => cleanup())

  it("has no axe violations on the default form", async () => {
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const { container } = render(
      <QueryClientProvider client={queryClient}>
        <LanguageProvider initialLang="en">
          <PrimerDesignPage />
        </LanguageProvider>
      </QueryClientProvider>,
    )
    const violations = await findA11yViolations(container)
    expect(violations).toEqual([])
  })
})
