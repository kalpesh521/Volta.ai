import { Link } from 'react-router'
import { Card } from '@/components/app/Card'
import { askSuryaaHref, SUGGESTED_QUESTIONS } from './library'

/** Starter questions that open Ask Suryaa, which answers from the files with page citations. */
export function AskDocumentsCard() {
  return (
    <Card title="Ask about your documents">
      <p className="text-[12px] text-ink-2">
        Suryaa answers from your files with page citations. If the answer isn’t in them, it says so.
      </p>
      <ul className="mt-4 flex flex-col items-start gap-2">
        {SUGGESTED_QUESTIONS.map((question) => (
          <li key={question}>
            <Link
              to={askSuryaaHref(question)}
              className="inline-flex min-h-9 items-center rounded-full border border-line px-3 text-[12px] text-ink-2 hover:border-volta/40 hover:text-ink"
            >
              {question}
            </Link>
          </li>
        ))}
      </ul>
    </Card>
  )
}
