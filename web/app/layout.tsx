import "./style.css";
export const metadata = {
  title: "ModelSwitch · Evaluation workspace",
  description: "Compare model quality, license evidence and migration risks.",
};
export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
