/**
 * Translation from the SF Symbol names the reference app stores in the
 * category table to Lucide icons. The database keeps the original names so a
 * backup stays interchangeable, and only this table decides what is drawn.
 */

import {
  Baby,
  Banknote,
  Book,
  BookOpen,
  Briefcase,
  BriefcaseMedical,
  Cable,
  Car,
  Carrot,
  ChartLine,
  CircleHelp,
  CirclePlus,
  ClockCheck,
  Dumbbell,
  Gamepad2,
  Gift,
  HandCoins,
  Heart,
  House,
  MailOpen,
  Package,
  PawPrint,
  Plane,
  Popcorn,
  GraduationCap,
  ShoppingBag,
  ShoppingBasket,
  Shirt,
  Smartphone,
  Sofa,
  Sparkles,
  SteeringWheel,
  Tag,
  Ticket,
  TrendingUp,
  Users,
  UsersRound,
  UsersRoundCollaboration,
  Utensils,
  Wine,
  Wrench,
  type LucideIcon,
} from "lucide-react"

const SF_TO_LUCIDE: Record<string, LucideIcon> = {
  "fork.knife": Utensils,
  "bag.fill": ShoppingBag,
  "basket.fill": ShoppingBasket,
  "car.fill": Car,
  "carrot.fill": Carrot,
  "popcorn.fill": Popcorn,
  "figure.run": Dumbbell,
  "gamecontroller.fill": Gamepad2,
  iphone: Smartphone,
  "tshirt.fill": Shirt,
  sparkles: Sparkles,
  "house.fill": House,
  "sofa.fill": Sofa,
  "figure.and.child.holdinghands": Baby,
  "figure.2.and.child.holdinghands": UsersRoundCollaboration,
  "person.2.fill": UsersRound,
  airplane: Plane,
  "wineglass.fill": Wine,
  "cable.connector": Cable,
  steeringwheel: SteeringWheel,
  "cross.case.fill": BriefcaseMedical,
  "books.vertical.fill": BookOpen,
  "graduationcap.fill": GraduationCap,
  "pawprint.fill": PawPrint,
  "envelope.fill": HandCoins,
  "gift.fill": Gift,
  "briefcase.fill": Briefcase,
  "wrench.and.screwdriver.fill": Wrench,
  "heart.fill": Heart,
  "ticket.fill": Ticket,
  "person.3.fill": Users,
  "shippingbox.fill": Package,
  "banknote.fill": Banknote,
  "clock.badge.checkmark.fill": ClockCheck,
  "chart.line.uptrend.xyaxis": TrendingUp,
  "envelope.open.fill": MailOpen,
  "plus.circle.fill": CirclePlus,
  "questionmark": CircleHelp,
  "tag.fill": Tag,
  "book.fill": Book,
  "chart.line.downtrend.xyaxis": ChartLine,
}

/** The icon a category is drawn with, or a question mark when the name is unknown. */
export function iconForSymbol(symbol: string | null | undefined): LucideIcon {
  return (symbol && SF_TO_LUCIDE[symbol]) || CircleHelp
}

/** The twelve symbols the category editor lets the user choose from. */
export const PICKER_SYMBOLS = [
  "fork.knife",
  "bag.fill",
  "car.fill",
  "house.fill",
  "heart.fill",
  "gift.fill",
  "book.fill",
  "pawprint.fill",
  "figure.run",
  "sparkles",
  "banknote.fill",
  "briefcase.fill",
]

export const PICKER_COLORS = ["F4A51C", "FF7A59", "2D9D78", "4A90E2", "AF72C9", "E15353", "8B6F5A", "65758B"]

/** A stored hex color such as F4A51C as a CSS color. */
export function hexColor(hex: string | null | undefined, fallback = "#888888"): string {
  const value = (hex ?? "").replace(/[^0-9a-f]/gi, "")
  return /^[0-9a-f]{6}$/i.test(value) ? `#${value}` : fallback
}
