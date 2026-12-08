import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

/** Turn [n], [1, 3] and [2-4] citation markers into links "#cite-n" that render as citation buttons. */
function linkCitations(md: string): string {
  return md.replace(/\[(\d+(?:\s*[,–-]\s*\d+)*)\](?!\()/g, (_m, inner: string) => {
    const ids: number[] = [];
    for (const part of inner.split(",")) {
      const r = part.split(/[–-]/).map((x) => parseInt(x.trim(), 10));
      if (r.length === 2 && r[0] <= r[1] && r[1] - r[0] < 30) for (let i = r[0]; i <= r[1]; i++) ids.push(i);
      else if (!Number.isNaN(r[0])) ids.push(r[0]);
    }
    return ids.map((n) => `[${n}](#cite-${n})`).join("");
  });
}

/** Markdown answer with raw HTML disabled (react-markdown never renders HTML unless a plugin allows it). */
export function Markdown({ text, onCite }: { text: string; onCite?: (n: number) => void }) {
  return (
    <div className="md">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          a({ href, children }) {
            const m = /^#cite-(\d+)$/.exec(href ?? "");
            if (m) {
              const n = Number(m[1]);
              return <button type="button" className="cite" aria-label={`Evidence ${n}`} onClick={() => onCite?.(n)}>{n}</button>;
            }
            return <a href={href} target="_blank" rel="noreferrer noopener">{children}</a>;
          },
        }}
      >
        {onCite ? linkCitations(text) : text}
      </ReactMarkdown>
    </div>
  );
}
