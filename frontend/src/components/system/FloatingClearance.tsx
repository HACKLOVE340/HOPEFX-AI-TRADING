/**
 * The space a page keeps at its end so its last line can scroll clear of the
 * floating chrome (the ⌘K Search hint, the support launcher, the ask dock).
 *
 * Measured at 390x844 on 2026-12-08: scrolled to the end of /assistant, the
 * composer's Send button sat under the support launcher and no scrolling could
 * move it clear, because the page ended at the viewport's bottom edge. The height comes
 * from the lanes the controls actually claim (`hub/floatingLanes.ts`), so a
 * moved or parked launcher changes it. It is decorative space only:
 * `aria-hidden`, never focusable.
 */
import React, { useEffect, useState } from 'react';

import { readFootprints, readLanes, scrollClearance, subscribeLanes } from '../../hub/floatingLanes';

function measure(): number {
  if (typeof window === 'undefined') return 0;
  return scrollClearance([...readLanes(), ...readFootprints()], window.innerHeight);
}

export const FloatingClearance: React.FC = () => {
  const [height, setHeight] = useState(measure);
  useEffect(() => {
    const update = () => setHeight(measure());
    update();
    const unsubscribe = subscribeLanes(update);
    window.addEventListener('resize', update);
    return () => {
      unsubscribe();
      window.removeEventListener('resize', update);
    };
  }, []);
  return <div aria-hidden="true" data-floating-clearance style={{ height: `${height}px`, flexShrink: 0 }} />;
};

export default FloatingClearance;
