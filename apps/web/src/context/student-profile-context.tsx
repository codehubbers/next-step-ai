"use client";

import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import {
  emptyStudentProfile,
  type StudentProfile,
} from "@/types/student";

type StudentProfileContextValue = {
  profile: StudentProfile;
  updateProfile: (updates: Partial<StudentProfile>) => void;
  resetProfile: () => void;
  isProfileComplete: boolean;
  isConfirmed: boolean;
  setIsConfirmed: (value: boolean) => void;
};

const StudentProfileContext =
  createContext<StudentProfileContextValue | null>(null);

export function StudentProfileProvider({
  children,
}: {
  children: ReactNode;
}) {
  const [profile, setProfile] =
    useState<StudentProfile>(emptyStudentProfile);

  const [isConfirmed, setIsConfirmed] = useState(false);

  const updateProfile = useCallback(
    (updates: Partial<StudentProfile>) => {
      setProfile((current) => ({ ...current, ...updates }));
      setIsConfirmed(false);
    },
    [],
  );

  const resetProfile = useCallback(() => {
    setProfile(emptyStudentProfile);
    setIsConfirmed(false);
  }, []);

  const isProfileComplete = useMemo(
    () =>
      Object.values(profile).every(
        (value) => value.trim().length > 0,
      ),
    [profile],
  );

  const value = useMemo(
    () => ({
      profile,
      updateProfile,
      resetProfile,
      isProfileComplete,
      isConfirmed,
      setIsConfirmed,
    }),
    [
      profile,
      updateProfile,
      resetProfile,
      isProfileComplete,
      isConfirmed,
    ],
  );

  return (
    <StudentProfileContext.Provider value={value}>
      {children}
    </StudentProfileContext.Provider>
  );
}

export function useStudentProfile() {
  const context = useContext(StudentProfileContext);

  if (!context) {
    throw new Error(
      "useStudentProfile must be used inside StudentProfileProvider",
    );
  }

  return context;
}
