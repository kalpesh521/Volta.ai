import { describe, expect, it } from 'vitest'
import {
  downloadName,
  extractionLabel,
  extractionNotice,
  isImageUpload,
  MAX_UPLOAD_BYTES,
  titleFromFile,
  uploadProblem,
} from './files'

describe('uploadProblem', () => {
  it('accepts the types the server can read, in any letter case', () => {
    for (const name of ['bill.pdf', 'WARRANTY.PDF', 'notes.txt', 'report.md', 'a.markdown'])
      expect(uploadProblem({ name, size: 10 })).toBeNull()
  })

  it('accepts bill photos', () => {
    for (const name of ['bill.jpg', 'BILL.JPEG', 'scan.png', 'photo.webp'])
      expect(uploadProblem({ name, size: 10 })).toBeNull()
  })

  it('rejects HEIC photos with a way out', () => {
    for (const name of ['IMG_0001.HEIC', 'bill.heif'])
      expect(uploadProblem({ name, size: 10 })).toMatch(/HEIC photos aren’t supported yet.*JPG or PNG/)
  })

  it('rejects other types even when dropped (drag-and-drop ignores the picker filter)', () => {
    for (const name of ['bill.gif', 'bill.docx', 'pdf', 'archive.pdf.zip'])
      expect(uploadProblem({ name, size: 10 })).toBe('Upload a PDF, a photo (JPG, PNG or WebP) or a text file.')
  })

  it('checks the type before the size, so an empty HEIC still explains HEIC', () => {
    expect(uploadProblem({ name: 'a.heic', size: 0 })).toMatch(/HEIC/)
  })

  it('rejects empty and oversized files', () => {
    expect(uploadProblem({ name: 'a.pdf', size: 0 })).toMatch(/empty/)
    expect(uploadProblem({ name: 'a.pdf', size: MAX_UPLOAD_BYTES })).toBeNull()
    expect(uploadProblem({ name: 'a.pdf', size: MAX_UPLOAD_BYTES + 1 })).toMatch(/15 MB/)
  })
})

describe('titleFromFile', () => {
  it('drops only the last extension', () => {
    expect(titleFromFile('March bill.v2.pdf')).toBe('March bill.v2')
    expect(titleFromFile('बिजली बिल.pdf')).toBe('बिजली बिल')
    expect(titleFromFile('.pdf')).toBe('.pdf')
  })
})

describe('downloadName', () => {
  it('uses the uploaded file name so the extension is kept', () => {
    expect(downloadName({ title: 'March bill', filename: 'मार्च "बिल".pdf' }, 'application/pdf')).toBe(
      'मार्च "बिल".pdf',
    )
  })

  it('falls back to the title plus the extension of the downloaded type', () => {
    expect(downloadName({ title: 'March bill', filename: null }, 'application/pdf')).toBe('March bill.pdf')
    expect(downloadName({ title: 'Notes', filename: 'noext' }, 'text/plain; charset=utf-8')).toBe('Notes.txt')
    expect(downloadName({ title: 'Already.md', filename: null }, 'text/markdown')).toBe('Already.md')
    expect(downloadName({ title: 'Odd', filename: null }, 'application/octet-stream')).toBe('Odd')
  })
})

describe('isImageUpload', () => {
  it('is true only for photos the server reads with OCR', () => {
    for (const name of ['a.jpg', 'a.JPEG', 'a.png', 'a.webp']) expect(isImageUpload({ name })).toBe(true)
    for (const name of ['a.pdf', 'a.txt', 'a.heic', 'jpg', 'a.jpg.zip']) expect(isImageUpload({ name })).toBe(false)
  })
})

describe('downloadName for photos', () => {
  it('adds the extension of the image type', () => {
    expect(downloadName({ title: 'Bill', filename: null }, 'image/jpeg')).toBe('Bill.jpg')
    expect(downloadName({ title: 'Bill', filename: null }, 'image/png')).toBe('Bill.png')
    expect(downloadName({ title: 'Bill', filename: null }, 'image/webp')).toBe('Bill.webp')
    expect(downloadName({ title: 'Bill', filename: 'IMG_1.jpeg' }, 'image/jpeg')).toBe('IMG_1.jpeg')
  })
})

describe('extractionNotice', () => {
  it('warns only when the text was read poorly', () => {
    expect(extractionNotice({ extraction_method: 'ocr', extraction_quality: 'good' })).toBeNull()
    expect(extractionNotice({})).toBeNull()
    expect(extractionNotice({ extraction_method: 'ocr', extraction_quality: 'low' })).toMatch(
      /Some text may be missing.*sharper photo/,
    )
  })
})

describe('extractionLabel', () => {
  it('marks photos and scans, and warns first when text may be missing', () => {
    expect(extractionLabel({ extraction_method: 'text', extraction_quality: 'good', filename: 'a.pdf' })).toBeNull()
    expect(extractionLabel({})).toBeNull()
    expect(extractionLabel({ extraction_method: 'ocr', extraction_quality: 'good', filename: 'bill.jpg' })).toBe(
      'Read from photo',
    )
    expect(extractionLabel({ extraction_method: 'ocr', extraction_quality: 'good', filename: 'scan.pdf' })).toBe(
      'Scanned',
    )
    expect(extractionLabel({ extraction_method: 'mixed', extraction_quality: 'good', filename: 'scan.pdf' })).toBe(
      'Scanned',
    )
    expect(extractionLabel({ extraction_method: 'ocr', extraction_quality: 'low', filename: 'bill.jpg' })).toBe(
      'Some text may be missing',
    )
  })
})
