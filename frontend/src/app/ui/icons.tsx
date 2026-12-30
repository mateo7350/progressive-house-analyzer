// Every icon of the app comes from here: one size, one line, in one place (boceto N28). Nobody else imports lucide-react and
// nobody can ask for another size or thickness (devserver/__tests__/icons.test.ts). The sidebar, the menus and the buttons
// draw the same glyph the same way.
import type { SVGProps } from 'react'
import {
  ArrowDown as ArrowDownGlyph,
  ArrowLeft as ArrowLeftGlyph,
  ArrowRight as ArrowRightGlyph,
  ArrowUp as ArrowUpGlyph,
  ArrowUpDown as ArrowUpDownGlyph,
  Check as CheckGlyph,
  ChevronDown as ChevronDownGlyph,
  ChevronLeft as ChevronLeftGlyph,
  ChevronRight as ChevronRightGlyph,
  ChevronUp as ChevronUpGlyph,
  CircleAlert as CircleAlertGlyph,
  CircleDashed as CircleDashedGlyph,
  Clock as ClockGlyph,
  Ellipsis as EllipsisGlyph,
  ExternalLink as ExternalLinkGlyph,
  FilePlus as FilePlusGlyph,
  Folder as FolderGlyph,
  FolderInput as FolderInputGlyph,
  FolderOpen as FolderOpenGlyph,
  Gamepad2 as Gamepad2Glyph,
  GripVertical as GripVerticalGlyph,
  Heart as HeartGlyph,
  Library as LibraryGlyph,
  List as ListGlyph,
  ListFilter as ListFilterGlyph,
  ListMusic as ListMusicGlyph,
  Lock as LockGlyph,
  Move as MoveGlyph,
  PanelLeftClose as PanelLeftCloseGlyph,
  PanelLeftOpen as PanelLeftOpenGlyph,
  Pause as PauseGlyph,
  Pencil as PencilGlyph,
  Play as PlayGlyph,
  Plus as PlusGlyph,
  RefreshCw as RefreshCwGlyph,
  Repeat as RepeatGlyph,
  Save as SaveGlyph,
  Search as SearchGlyph,
  Settings as SettingsGlyph,
  Star as StarGlyph,
  Trash2 as Trash2Glyph,
  TrendingDown as TrendingDownGlyph,
  TrendingUp as TrendingUpGlyph,
  TriangleAlert as TriangleAlertGlyph,
  Volume2 as Volume2Glyph,
  Wrench as WrenchGlyph,
  X as XGlyph,
  type LucideIcon,
} from 'lucide-react'

type IconProps = Omit<SVGProps<SVGSVGElement>, 'ref' | 'width' | 'height' | 'strokeWidth'>

const SIZE = 16
/** The one big one: the tick of «Listo». */
const BIG = 24
const LINE = 1.75

function icon(Glyph: LucideIcon, size = SIZE) {
  return function Icon(props: IconProps) {
    return <Glyph {...props} size={size} strokeWidth={LINE} absoluteStrokeWidth />
  }
}

export const ArrowDown = icon(ArrowDownGlyph)
export const ArrowLeft = icon(ArrowLeftGlyph)
export const ArrowRight = icon(ArrowRightGlyph)
export const ArrowUp = icon(ArrowUpGlyph)
export const ArrowUpDown = icon(ArrowUpDownGlyph)
export const Check = icon(CheckGlyph)
export const DoneCheck = icon(CheckGlyph, BIG)
export const ChevronDown = icon(ChevronDownGlyph)
export const ChevronLeft = icon(ChevronLeftGlyph)
export const ChevronRight = icon(ChevronRightGlyph)
export const ChevronUp = icon(ChevronUpGlyph)
export const CircleAlert = icon(CircleAlertGlyph)
export const CircleDashed = icon(CircleDashedGlyph)
export const Clock = icon(ClockGlyph)
export const Ellipsis = icon(EllipsisGlyph)
export const ExternalLink = icon(ExternalLinkGlyph)
export const FilePlus = icon(FilePlusGlyph)
export const Folder = icon(FolderGlyph)
export const FolderInput = icon(FolderInputGlyph)
export const FolderOpen = icon(FolderOpenGlyph)
export const Gamepad2 = icon(Gamepad2Glyph)
export const GripVertical = icon(GripVerticalGlyph)
export const Heart = icon(HeartGlyph)
export const Library = icon(LibraryGlyph)
export const List = icon(ListGlyph)
export const ListFilter = icon(ListFilterGlyph)
export const ListMusic = icon(ListMusicGlyph)
export const Lock = icon(LockGlyph)
export const Move = icon(MoveGlyph)
export const PanelLeftClose = icon(PanelLeftCloseGlyph)
export const PanelLeftOpen = icon(PanelLeftOpenGlyph)
export const Pause = icon(PauseGlyph)
export const Pencil = icon(PencilGlyph)
export const Play = icon(PlayGlyph)
export const Plus = icon(PlusGlyph)
export const RefreshCw = icon(RefreshCwGlyph)
export const Repeat = icon(RepeatGlyph)
export const Save = icon(SaveGlyph)
export const Search = icon(SearchGlyph)
export const Settings = icon(SettingsGlyph)
export const Star = icon(StarGlyph)
export const Trash2 = icon(Trash2Glyph)
export const TrendingDown = icon(TrendingDownGlyph)
export const TrendingUp = icon(TrendingUpGlyph)
export const TriangleAlert = icon(TriangleAlertGlyph)
export const Volume2 = icon(Volume2Glyph)
export const Wrench = icon(WrenchGlyph)
export const X = icon(XGlyph)
