import type { MouseEvent, PointerEvent } from 'react';

/**
 * 마우스/터치 공통 탭 처리. pointerup으로 받고, 키보드 활성화(click의 detail === 0)만 click으로 받는다.
 * 실제 포인터 입력은 pointerup 뒤에 click(detail >= 1)이 따라오므로 이중 호출되지 않는다.
 */
export function tapProps(handler: () => void) {
  return {
    onPointerUp: (e: PointerEvent<HTMLElement>) => {
      e.preventDefault();
      // 터치는 암묵적 포인터 캡처로 손가락이 벗어나도 원래 요소에 pointerup이 오므로, 놓은 위치가 요소 안일 때만 탭으로 본다.
      const r = e.currentTarget.getBoundingClientRect();
      if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) return;
      handler();
    },
    onClick: (e: MouseEvent) => {
      if (e.detail === 0) handler();
    },
  };
}
