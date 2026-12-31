import type { MouseEvent, PointerEvent } from 'react';

/**
 * 마우스/터치 공통 탭 처리. pointerup으로 받고, 키보드 활성화(click의 detail === 0)만 click으로 받는다.
 * 실제 포인터 입력은 pointerup 뒤에 click(detail >= 1)이 따라오므로 이중 호출되지 않는다.
 */
export function tapProps(handler: () => void) {
  return {
    onPointerUp: (e: PointerEvent) => {
      e.preventDefault();
      handler();
    },
    onClick: (e: MouseEvent) => {
      if (e.detail === 0) handler();
    },
  };
}
