// 12-05 창끼리 설정 맞추기: 나란히 보기(본 창)에서 지도 칩을 끄면 따로 떠 있는 미니맵 창에도 바로 반영되게.
// 두 창은 같은 출처라 localStorage 를 같이 쓰지만, 각 창의 React 상태는 처음 한 번만 읽어서 다른 창이 바꾼 값을 몰랐다.
// storage 이벤트는 값을 쓴 창이 아닌 다른 창에만 오므로, 받은 쪽은 다시 읽기만 하면 되고 되돌림 반복이 생기지 않는다.
import { useEffect, useRef } from "react";

/** 다른 창이 localStorage 의 이 키들을 바꾸면 해당 함수를 부른다. key 가 null(전체 지움)이면 전부 부른다.
 *  함수는 매 렌더의 최신 것을 쓴다(지금 맵·기본값 같은 값을 그대로 읽을 수 있게). */
export function useStorageSync(handlers: Record<string, () => void>): void {
  const ref = useRef(handlers);
  ref.current = handlers;
  useEffect(() => {
    const on = (e: StorageEvent) => {
      if (e.storageArea && e.storageArea !== window.localStorage) return;
      const h = ref.current;
      if (e.key == null) {
        Object.values(h).forEach((f) => f());
        return;
      }
      h[e.key]?.();
    };
    window.addEventListener("storage", on);
    return () => window.removeEventListener("storage", on);
  }, []);
}
