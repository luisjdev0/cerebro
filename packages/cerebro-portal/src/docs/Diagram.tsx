import { ArrowDown } from 'lucide-react';
import { parseDiagram } from './diagram';

export function Diagram({ source }: { source: string }) {
  return (
    <div className="cb-diagram">
      {parseDiagram(source).map((step, i) =>
        step.kind === 'arrow' ? (
          <p key={i} className="cb-diagram__arrow">
            <ArrowDown size={16} aria-hidden />
            {step.text && <span>{step.text}</span>}
          </p>
        ) : (
          <div key={i} className="cb-diagram__row">
            {step.label && <p className="cb-diagram__label">{step.label}</p>}
            <ul>
              {step.boxes.map((box, j) => (
                <li key={j}>
                  <b>{box.name}</b>
                  {box.detail && <span>{box.detail}</span>}
                </li>
              ))}
            </ul>
          </div>
        ),
      )}
    </div>
  );
}
