import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { useI18n } from "@/shared/lib/i18n"
import { Construction } from "lucide-react"

/**
 * Generic "coming soon" placeholder for feature pages that aren't yet built out.
 */
export default function FeaturePlaceholder({ title, description }) {
  const { language } = useI18n()
  return (
    <Card className="mx-auto max-w-2xl">
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Construction className="h-5 w-5 text-warning" aria-hidden="true" />
          {title}
        </CardTitle>
      </CardHeader>
      <CardContent className="text-sm text-muted-foreground">
        <p>
          {description || (language === "zh"
            ? "此功能正在开发中，将在后续版本中提供。"
            : "This feature is under construction and will be available in a future release.")}
        </p>
      </CardContent>
    </Card>
  )
}
