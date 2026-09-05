import type { Metadata } from "next";
import { Inter } from "next/font/google";
import { I18nProvider } from "@/lib/i18n";
import "./globals.css";

const inter = Inter({
  subsets: ["latin"],
  variable: "--font-inter",
  display: "swap",
});

export const metadata: Metadata = {
  title: "Basira — AI retinal screening",
  description:
    "Council-of-doctors AI retinal screening and decision support for eye clinics.",
};

/**
 * Applies the stored UI language to <html lang/dir> before first paint.
 * Without it an Arabic user sees a left-to-right frame flash on every load and
 * the whole layout jumps once React hydrates.
 */
const LANG_BOOTSTRAP = `(function(){try{var l=localStorage.getItem("basira_lang");if(l==="en"||l==="fr"||l==="ar"){document.documentElement.lang=l;document.documentElement.dir=l==="ar"?"rtl":"ltr";}}catch(e){}})();`;

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en" dir="ltr" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: LANG_BOOTSTRAP }} />
      </head>
      <body className={`${inter.variable} font-sans`}>
        <I18nProvider>{children}</I18nProvider>
      </body>
    </html>
  );
}
