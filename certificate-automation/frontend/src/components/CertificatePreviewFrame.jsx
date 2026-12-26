import { useEffect, useRef, useState } from "react";

export function CertificatePreviewFrame({ html, zoom = "fit" }) {
  const stageRef = useRef(null);
  const [fitScale, setFitScale] = useState(0.75);

  useEffect(() => {
    function updateScale() {
      const stage = stageRef.current;
      if (!stage) return;
      const availableWidth = Math.max(1, stage.clientWidth - 40);
      setFitScale(Math.min(1, availableWidth / 1123));
    }

    updateScale();
    window.addEventListener("resize", updateScale);
    return () => window.removeEventListener("resize", updateScale);
  }, [html]);

  const activeScale = zoom === "actual" ? 1 : fitScale;

  return (
    <div className="preview-stage" ref={stageRef}>
      {html ? (
        <div
          className="preview-viewport"
          style={{
            width: `${1123 * activeScale}px`,
            height: `${794 * activeScale}px`,
          }}
        >
          <iframe
            title="Certificate Preview"
            srcDoc={html}
            className="preview-iframe"
            style={{
              width: "1123px",
              height: "794px",
              transform: `scale(${activeScale})`,
            }}
          />
        </div>
      ) : (
        <div className="empty-block">
          <p>Loading certificate template...</p>
        </div>
      )}
    </div>
  );
}
