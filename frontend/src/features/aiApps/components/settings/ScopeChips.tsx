import { Badge } from '@/components/app/Badge'
import { isSensitiveScope, scopeLabel } from '../../view'

export function ScopeChips({ scopes }: { scopes: readonly string[] }) {
  return (
    <ul aria-label="Permissions" className="flex flex-wrap gap-1.5">
      {scopes.map((scope) => (
        <li key={scope}>
          <Badge tone={isSensitiveScope(scope) ? 'orange' : 'neutral'}>{scopeLabel(scope)}</Badge>
        </li>
      ))}
    </ul>
  )
}
