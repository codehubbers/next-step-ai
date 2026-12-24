import { ThemeProvider } from "../provider/theme-provider";
import { StudentProfileProvider } from "@/context/student-profile-context";

export default function BaseLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <ThemeProvider
      attribute="class"
      defaultTheme="system"
      enableSystem
      disableTransitionOnChange
    >
      <StudentProfileProvider>
        {children}
      </StudentProfileProvider>
    </ThemeProvider>
  );
}
