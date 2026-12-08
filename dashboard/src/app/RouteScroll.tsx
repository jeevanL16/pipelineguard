import { useEffect, useLayoutEffect, useRef } from "react";
import { useLocation, useNavigationType } from "react-router-dom";

export function RouteScroll() {
  const { key, pathname, hash } = useLocation();
  const navigation = useNavigationType();
  const previousPath = useRef(pathname);
  const positions = useRef(new Map<string, number>());

  useEffect(() => {
    const restoration = window.history.scrollRestoration;
    window.history.scrollRestoration = "manual";
    return () => { window.history.scrollRestoration = restoration; };
  }, []);

  useLayoutEffect(() => {
    const changedPage = previousPath.current !== pathname;
    previousPath.current = pathname;
    let observer: ResizeObserver | undefined;
    if (changedPage && !hash) {
      const y = navigation === "POP" ? positions.current.get(key) ?? 0 : 0;
      const restore = () => {
        window.scrollTo(0, y);
        if (window.scrollY >= y) observer?.disconnect();
      };
      if (y > 0 && document.documentElement.scrollHeight - innerHeight < y) {
        observer = new ResizeObserver(restore);
        observer.observe(document.getElementById("root")!);
      }
      restore();
    }
    const remember = () => {
      positions.current.set(key, window.scrollY);
      if (positions.current.size > 100) {
        const first = positions.current.keys().next().value;
        if (first) positions.current.delete(first);
      }
    };
    window.addEventListener("scroll", remember, { passive: true });
    return () => {
      remember();
      observer?.disconnect();
      window.removeEventListener("scroll", remember);
    };
  }, [hash, key, navigation, pathname]);

  return null;
}
