import Link from "next/link";

export default function NotFound() {
  return (
    <div className="py-20 text-center">
      <h1 className="text-2xl font-semibold">Page not found</h1>
      <p className="mt-2 text-ink-muted">This page does not exist. Go back to the overview to continue.</p>
      <Link href="/" className="mt-6 inline-block text-signal">Open the overview</Link>
    </div>
  );
}
