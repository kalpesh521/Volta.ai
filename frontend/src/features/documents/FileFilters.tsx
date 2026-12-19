import { ChoiceChips } from '@/components/app/Choice'
import { FILE_FILTERS, type FileFilter } from './library'

/** The All · Bills · Warranties · Manuals chips above the file list, each with its count. */
export function FileFilters({
  value,
  counts,
  onChange,
}: {
  value: FileFilter
  counts: Record<FileFilter, number>
  onChange: (value: FileFilter) => void
}) {
  const options = FILE_FILTERS.map((option) => ({ ...option, count: counts[option.value] }))
  return <ChoiceChips label="Show files" value={value} options={options} onChange={onChange} />
}
