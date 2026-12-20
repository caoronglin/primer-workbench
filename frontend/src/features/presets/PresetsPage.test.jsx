// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest"
import { cleanup, render } from "@testing-library/react"
import { LanguageProvider } from "@/shared/lib/i18n"
import PresetsPage from "./PresetsPage"
import { findA11yViolations } from "@/test-utils/a11y"

vi.mock("@/shared/api/hooks", () => ({
  usePresets: () => ({
    isLoading: false,
    data: {
      default_preset: "qpcr",
      presets: [
        {
          id: "qpcr",
          name: "qPCR 定量",
          name_en: "qPCR Quantification",
          description: "标准 qPCR 模板",
          description_en: "Standard qPCR preset",
          builtin: true,
          global_args: {
            PRIMER_OPT_TM: 60,
            PRIMER_OPT_SIZE: 20,
            PRIMER_PRODUCT_SIZE_RANGE: [80, 200],
          },
        },
        {
          id: "custom_1",
          name: "自定义模板",
          name_en: "Custom preset",
          description: "实验模板",
          description_en: "Lab preset",
          builtin: false,
          template_type: "pcr",
          global_args: {},
        },
      ],
    },
  }),
  useCreatePreset: () => ({ mutateAsync: vi.fn() }),
  useDeletePreset: () => ({ mutateAsync: vi.fn() }),
}))

describe("PresetsPage accessibility", () => {
  afterEach(() => cleanup())

  it("has no axe violations in the preset list", async () => {
    const { container } = render(
      <LanguageProvider initialLang="en">
        <PresetsPage />
      </LanguageProvider>,
    )
    const violations = await findA11yViolations(container)
    expect(violations).toEqual([])
  })
})
