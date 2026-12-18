import { useEffect, useRef, useState } from 'react';
import mermaid from 'mermaid';

mermaid.initialize({
  startOnLoad: false,
  theme: 'base',
  themeVariables: {
    fontFamily: ' ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif',
    fontSize: '14px',
    primaryColor: '#e6f7ff',
    primaryTextColor: '#096dd9',
    primaryBorderColor: '#1890ff',
    lineColor: '#8c8c8c',
    secondaryColor: '#f9f0ff',
    tertiaryColor: '#f6ffed',
    background: '#ffffff',
    mainBkg: '#e6f7ff',
    nodeBorder: '#1890ff',
    clusterBkg: '#fafbfc',
    clusterBorder: '#d9d9d9',
    edgeLabelBackground: '#fff',
  },
  flowchart: {
    curve: 'basis',
    padding: 16,
    nodeSpacing: 50,
    rankSpacing: 60,
  },
});

let idCounter = 0;

interface MermaidProps {
  chart: string;
  caption?: string;
}

export default function Mermaid({ chart, caption }: MermaidProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const [svg, setSvg] = useState<string>('');
  const [error, setError] = useState<string>('');

  useEffect(() => {
    let cancelled = false;
    const id = `mermaid-${++idCounter}`;
    mermaid
      .render(id, chart)
      .then(({ svg: rendered }: { svg: string }) => {
        if (!cancelled) {
          setSvg(rendered);
          setError('');
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : String(err));
          setSvg('');
        }
      });
    return () => {
      cancelled = true;
    };
  }, [chart]);

  if (error) {
    return (
      <div style={{ padding: 12, background: '#fff1f0', border: '1px solid #ffa39e', borderRadius: 8, color: '#cf1322', fontSize: 12 }}>
        Mermaid render error: {error}
        <pre style={{ marginTop: 8, fontSize: 11, color: '#595959', whiteSpace: 'pre-wrap' }}>{chart}</pre>
      </div>
    );
  }

  return (
    <div ref={containerRef} className="mermaid-container" style={{ textAlign: 'center' }}>
      <div dangerouslySetInnerHTML={{ __html: svg }} />
      {caption && (
        <div style={{ fontSize: 12, color: '#6b7280', marginTop: 8, fontStyle: 'italic' }}>{caption}</div>
      )}
    </div>
  );
}
