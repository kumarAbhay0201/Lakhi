import { notFound } from "next/navigation";
import Demo from "./Demo";

export default function Page() {
  // Development only: there is no sign-in here and the media is local.
  if (process.env.NODE_ENV === "production") notFound();
  return <Demo />;
}
