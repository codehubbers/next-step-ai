"use client";

import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type Dispatch,
  type SetStateAction,
} from "react";

export function useSessionStorage<T>(
  key: string,
  initialValue: T,
): readonly [T, Dispatch<SetStateAction<T>>, () => void] {
  const [value, setValueState] = useState(initialValue);
  const valueRef = useRef(value);
  const initialValueRef = useRef(initialValue);

  useEffect(() => {
    const storedValue = window.sessionStorage.getItem(key);
    const nextValue =
      storedValue === null
        ? initialValueRef.current
        : (JSON.parse(storedValue) as T);

    valueRef.current = nextValue;
    setValueState(nextValue);
  }, [key]);

  const setValue: Dispatch<SetStateAction<T>> = useCallback(
    (nextValueOrUpdater) => {
      const nextValue =
        typeof nextValueOrUpdater === "function"
          ? (nextValueOrUpdater as (previousValue: T) => T)(valueRef.current)
          : nextValueOrUpdater;
      const serializedValue = JSON.stringify(nextValue);

      if (serializedValue === undefined) {
        throw new TypeError(
          "Session storage values must be JSON-serializable.",
        );
      }

      window.sessionStorage.setItem(key, serializedValue);
      valueRef.current = nextValue;
      setValueState(nextValue);
    },
    [key],
  );

  const removeValue = useCallback(() => {
    window.sessionStorage.removeItem(key);
    valueRef.current = initialValueRef.current;
    setValueState(initialValueRef.current);
  }, [key]);

  return [value, setValue, removeValue];
}
