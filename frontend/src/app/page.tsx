import { Suspense } from "react";

import { Chat } from "@/components/chat/chat";

// Chat reads ?s= (which conversation to show) with useSearchParams, so it renders in
// the browser; Suspense keeps the rest of the page statically rendered.
export default function Home() {
  return (
    <Suspense>
      <Chat />
    </Suspense>
  );
}
