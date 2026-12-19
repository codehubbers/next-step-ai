import { ThemeProvider } from "../provider/theme-provider";

export default function BaseLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <main>
      <ThemeProvider
        attribute="class"
        defaultTheme="system"
        enableSystem
        disableTransitionOnChange
      >
        {children}
      </ThemeProvider>
    </main>
  );
}
