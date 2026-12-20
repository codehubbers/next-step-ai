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
    let nextValue = initialValueRef.current;

    if (storedValue !== null) {
      try {
        nextValue = JSON.parse(storedValue) as T;
      } catch (error) {
        if (!(error instanceof SyntaxError)) throw error;

        console.warn("Invalid sessionStorage value; resetting it.", error);
        window.sessionStorage.removeItem(key);
      }
    }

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
