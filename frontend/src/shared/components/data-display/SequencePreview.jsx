import { useEffect, useState } from "react"
import { Button } from "@/components/ui/button"
import { Copy } from "lucide-react"

/**
 * 序列文本预览 —— 与门户「代码预览」同一视觉语言（等宽 + 行号 + 语言标识）。
 *
 * primer3 的输入是 FASTA/文本序列，用户在粘贴或上传后往往需要确认换行、
 * 序列名与碱基行是否被正确解析。预览只读，不改输入。
 */
export default function SequencePreview({ text, language = "FASTA", maxHeight = 320 }) {
  const [copied, setCopied] = useState(false)
  const [wrap, setWrap] = useState(false)
  const lines = (text ?? "").split("\n")
  // 长序列可能有数万行；按 1000 行分段渲染，避免一次创建大量 DOM。
  const [visibleLines, setVisibleLines] = useState(1000)
  useEffect(() => setVisibleLines(1000), [text])
  const rendered = lines.slice(0, visibleLines)

  const copy = async () => {
    try {
      await navigator.clipboard?.writeText(text ?? "")
      setCopied(true)
      setTimeout(() => setCopied(false), 1500)
    } catch {
      /* 剪贴板不可用时静默忽略 */
    }
  }

  if (!text) return null

  return (
    <div
      style={{
        border: "1px solid var(--border, #e5e7eb)",
        borderRadius: 8,
        overflow: "hidden",
      }}
    >
      <div
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          gap: 8,
          padding: "6px 10px",
          fontSize: 12,
          color: "var(--muted-foreground, #6b7280)",
          borderBottom: "1px solid var(--border, #e5e7eb)",
        }}
      >
        <span>
          {language} · {lines.length} 行
        </span>
        <Button type="button" variant="ghost" size="sm" onClick={copy}>
          <Copy aria-hidden="true" /> {copied ? "已复制" : "复制"}
        </Button>
        <Button type="button" variant="ghost" size="sm" onClick={() => setWrap((v) => !v)}>
          {wrap ? "不换行" : "自动换行"}
        </Button>
      </div>
      <pre
        style={{
          margin: 0,
          maxHeight,
          overflow: "auto",
          padding: 12,
          fontSize: 12,
          lineHeight: 1.6,
          fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace",
        }}
      >
        {rendered.map((line, i) => (
          <div key={i} style={{ display: "flex", gap: 12 }}>
            <span
              style={{
                minWidth: 34,
                textAlign: "right",
                userSelect: "none",
                color: "var(--muted-foreground, #9ca3af)",
              }}
            >
              {i + 1}
            </span>
            <span style={{ whiteSpace: wrap ? "pre-wrap" : "pre" }}>{line || " "}</span>
          </div>
        ))}
      </pre>
      {visibleLines < lines.length ? (
        <Button
          type="button"
          variant="outline"
          size="sm"
          className="w-full"
          onClick={() => setVisibleLines((n) => Math.min(n + 1000, lines.length))}
        >
          显示后续 {Math.min(1000, lines.length - visibleLines)} 行（剩余 {lines.length - visibleLines} 行）
        </Button>
      ) : null}
    </div>
  )
}
