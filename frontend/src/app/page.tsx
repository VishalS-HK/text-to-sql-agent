// The chat page. For now only the empty state: the message list and input come next.
const EXAMPLES = [
  "Which 5 films were rented the most?",
  "How much revenue did each store make per month in 2022?",
  "Which film categories bring in the most revenue?",
];

export default function Home() {
  return (
    <div className="mx-auto flex w-full max-w-2xl flex-1 flex-col justify-center gap-6 p-6">
      <div className="space-y-2">
        <h1 className="text-2xl font-semibold tracking-tight">Ask the database a question</h1>
        <p className="text-muted-foreground">
          Plain English in, SQL and results out, from the Pagila DVD-rental sample database.
          Follow-ups such as &ldquo;now only for store 1&rdquo; refine the last answer.
        </p>
      </div>
      <ul className="space-y-2 text-sm">
        {EXAMPLES.map((example) => (
          <li key={example} className="rounded-lg border px-3 py-2 text-muted-foreground">
            {example}
          </li>
        ))}
      </ul>
    </div>
  );
}
