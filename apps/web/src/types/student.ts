export type StudentProfile = {
  fullName: string;
  countryOfResidence: string;
  educationLevel: string;
  graduationYear: string;
  intendedMajor: string;
  academicScore: string;
  annualBudget: string;
  campusPreference: string;
};

export const emptyStudentProfile: StudentProfile = {
  fullName: "",
  countryOfResidence: "",
  educationLevel: "",
  graduationYear: "",
  intendedMajor: "",
  academicScore: "",
  annualBudget: "",
  campusPreference: "",
};

export const profileFields = [
  "fullName",
  "countryOfResidence",
  "educationLevel",
  "graduationYear",
  "intendedMajor",
  "academicScore",
  "annualBudget",
  "campusPreference",
] as const;
