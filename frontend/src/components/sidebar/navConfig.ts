/**
 * navConfig.ts
 * Single source of truth for sidebar navigation.
 *
 * One entry is one page (owner, 2026-12-07; docs/frontend/
 * INSTITUTIONAL_PAGE_STANDARD.md, section N). Every destination a role may
 * open is a row in the sidebar, inside a collapsible labelled group. There is
 * no intermediate "hub" page: the five hubs that used to stand in for fifty
 * rows (/analytics, /community, /account, /operations, and the AI hub) were
 * pages whose only content was links to other pages, and the owner rejected
 * them. Their routes now redirect to a real page (App.tsx).
 *
 * Each item declares: which plan unlocks it, whether it is admin-only, and
 * which group it belongs to. The groups follow how a trading desk is
 * organised — execution, the book, risk, markets and research, the strategy
 * lab, AI, community, the account, and running the platform — not how the
 * code is filed.
 */

export type NavGroup =
  | 'trading'
  | 'portfolio'
  | 'risk'
  | 'markets'
  | 'strategy'
  | 'ai'
  | 'community'
  | 'account'
  | 'operations'
  | 'superadmin';

import type { LucideIcon } from 'lucide-react';
import {
  Activity,
  Bell,
  BellRing,
  BookOpen,
  Bot,
  Boxes,
  Brain,
  Briefcase,
  Calculator,
  Calendar,
  CreditCard,
  DollarSign,
  Eye,
  FlaskConical,
  Gauge,
  Globe,
  GraduationCap,
  Handshake,
  Hash,
  Headphones,
  LifeBuoy,
  HeartPulse,
  IdCard,
  LayoutDashboard,
  LineChart,
  Link2,
  Medal,
  MessageSquare,
  Microscope,
  Newspaper,
  NotebookPen,
  PieChart,
  Power,
  Puzzle,
  Radiation,
  Radio,
  Repeat,
  Rewind,
  Ruler,
  SatelliteDish,
  ClipboardList,
  ScanSearch,
  ScrollText,
  Search,
  Settings,
  Shield,
  ShieldAlert,
  ShieldCheck,
  ShoppingCart,
  Smartphone,
  Sparkles,
  Star,
  Tag,
  Terminal,
  TrendingUp,
  Trophy,
  User,
  Users,
  UsersRound,
  Wallet,
  Wrench,
} from 'lucide-react';

import type { Plan } from '../../lib/subscription';

export interface NavItem {
  path: string;
  label: string;
  /** Lucide icon COMPONENT, not a string.
   *  Emoji were used here previously — 129-181 per rendered page. They render
   *  differently on every OS, cannot inherit `currentColor` so they ignore
   *  theme/hover/disabled state, are announced literally by screen readers,
   *  and cannot sit on the optical grid. See audit F170. */
  icon: LucideIcon;
  group: NavGroup;
  /** Minimum plan required. Admins always bypass. */
  plan?: Plan;
  /** If true, only admin/superadmin can see this item */
  adminOnly?: boolean;
  /** If true, only superadmin can see this item */
  superAdminOnly?: boolean;
  /** Feature key used by SubscriptionGate */
  featureKey?: string;
  /**
   * Hidden from the Super Admin, who has their own page for the same job.
   * Only the trader assistant uses it: one assistant page per role.
   */
  hideForSuperAdmin?: boolean;
}

export const NAV_GROUPS: { id: NavGroup; label: string }[] = [
  { id: 'trading',    label: 'Trading'               },
  { id: 'portfolio',  label: 'Portfolio & Analytics' },
  { id: 'risk',       label: 'Risk'                  },
  { id: 'markets',    label: 'Markets & Research'    },
  { id: 'strategy',   label: 'Strategy Lab'          },
  { id: 'ai',         label: 'AI'                    },
  { id: 'community',  label: 'Community'             },
  { id: 'account',    label: 'Account'               },
  { id: 'operations', label: 'Operations'            },
  { id: 'superadmin', label: 'Super Admin'           },
];

export const NAV_ITEMS: NavItem[] = [
  // ── Trading: execution and the working blotter ────────────────────────────
  { path: '/dashboard',        label: 'Dashboard',        icon: LayoutDashboard, group: 'trading', plan: 'free', featureKey: 'dashboard' },
  { path: '/trading-terminal', label: 'Trading terminal', icon: TrendingUp, group: 'trading', plan: 'free', featureKey: 'trade' },
  { path: '/trade',            label: 'Trade',            icon: TrendingUp, group: 'trading', plan: 'free', featureKey: 'trade' },
  { path: '/terminal',         label: 'Terminal',         icon: Terminal, group: 'trading', plan: 'professional', featureKey: 'terminal' },
  { path: '/orders',           label: 'Orders',           icon: ClipboardList, group: 'trading', plan: 'free', featureKey: 'trade' },
  { path: '/watchlist',        label: 'Watchlist',        icon: Eye, group: 'trading', plan: 'free', featureKey: 'watchlist' },
  { path: '/alerts',           label: 'Price Alerts',     icon: Bell, group: 'trading', plan: 'starter', featureKey: 'alerts' },
  { path: '/bot',              label: 'Bot Operations',   icon: Power, group: 'trading', plan: 'free', featureKey: 'trade' },
  { path: '/journal',          label: 'Trade Journal',    icon: NotebookPen, group: 'trading', plan: 'free', featureKey: 'journal' },

  // ── Portfolio & Analytics: the book and how it performed ──────────────────
  { path: '/portfolio',    label: 'Portfolio',      icon: Briefcase, group: 'portfolio', plan: 'free', featureKey: 'portfolio' },
  { path: '/performance',  label: 'Performance',    icon: Trophy, group: 'portfolio', plan: 'free', featureKey: 'performance' },
  { path: '/pnl',          label: 'P&L Dashboard',  icon: DollarSign, group: 'portfolio', plan: 'free', featureKey: 'performance' },
  { path: '/tca',          label: 'TCA',            icon: PieChart, group: 'portfolio', plan: 'professional', featureKey: 'tca' },
  { path: '/transparency', label: 'Transparency',   icon: ScanSearch, group: 'portfolio', plan: 'free' },

  // ── Risk ──────────────────────────────────────────────────────────────────
  { path: '/risk-calculator', label: 'Risk Calculator', icon: Calculator, group: 'risk', plan: 'starter', featureKey: 'risk-calculator' },
  { path: '/prop-firm',       label: 'Prop Firm',       icon: Shield, group: 'risk', plan: 'professional', featureKey: 'prop-firm' },
  { path: '/correlation',     label: 'Correlation',     icon: Link2, group: 'risk', plan: 'professional', featureKey: 'correlation' },

  // ── Markets & Research ────────────────────────────────────────────────────
  { path: '/calendar',     label: 'Economic Calendar',     icon: Calendar, group: 'markets', plan: 'free', featureKey: 'calendar' },
  { path: '/news',         label: 'News & Sentiment',      icon: Newspaper, group: 'markets', plan: 'free' },
  { path: '/signals',      label: 'Signal Feed',           icon: Radio, group: 'markets', plan: 'professional', featureKey: 'signals' },
  { path: '/geopolitical', label: 'Geopolitical Research', icon: Globe, group: 'markets', plan: 'professional', featureKey: 'geopolitical' },
  { path: '/research',     label: 'Research',              icon: Microscope, group: 'markets', plan: 'enterprise', featureKey: 'research' },
  { path: '/replay',       label: 'Market Replay',         icon: Rewind, group: 'markets', plan: 'enterprise', featureKey: 'replay' },

  // ── Strategy Lab ──────────────────────────────────────────────────────────
  { path: '/backtest',         label: 'Backtest',         icon: FlaskConical, group: 'strategy', plan: 'professional', featureKey: 'backtest' },
  { path: '/walk-forward',     label: 'Walk-Forward',     icon: LineChart, group: 'strategy', plan: 'professional', featureKey: 'walk-forward' },
  { path: '/ab-testing',       label: 'A/B Testing',      icon: FlaskConical, group: 'strategy', plan: 'professional', featureKey: 'ab-testing' },
  { path: '/strategy-builder', label: 'Strategy Builder', icon: Puzzle, group: 'strategy', plan: 'professional', featureKey: 'strategy-builder' },
  { path: '/indicators',       label: 'Indicators',       icon: Ruler, group: 'strategy', plan: 'professional', featureKey: 'indicators' },
  { path: '/pattern-detector', label: 'Pattern Detector', icon: Search, group: 'strategy', plan: 'professional', featureKey: 'pattern-detector' },

  // ── AI ────────────────────────────────────────────────────────────────────
  // The one assistant page for traders. The Super Admin has their own
  // (/admin/assistant), so this row is hidden from them: one page per role.
  { path: '/assistant',    label: 'Assistant',       icon: MessageSquare, group: 'ai', plan: 'free', hideForSuperAdmin: true },
  { path: '/ai-workspace', label: 'AI Workspace',    icon: Bot, group: 'ai', plan: 'free', featureKey: 'dashboard' },
  { path: '/intelligence', label: 'AI Intelligence', icon: Sparkles, group: 'ai', plan: 'professional', featureKey: 'ai-strategy' },
  { path: '/nuclear',      label: 'Nuclear AI',      icon: Radiation, group: 'ai', plan: 'professional', featureKey: 'nuclear' },

  // ── Community ─────────────────────────────────────────────────────────────
  { path: '/leaderboard',  label: 'Leaderboard',    icon: Medal, group: 'community', plan: 'free', featureKey: 'leaderboard' },
  { path: '/copy-trading', label: 'Copy Trading',   icon: Repeat, group: 'community', plan: 'professional', featureKey: 'copy-trading' },
  { path: '/marketplace',  label: 'Marketplace',    icon: ShoppingCart, group: 'community', plan: 'free', featureKey: 'marketplace' },
  { path: '/teams',        label: 'Teams',          icon: Users, group: 'community', plan: 'enterprise', featureKey: 'teams' },
  { path: '/chat',         label: 'Community Rooms', icon: Hash, group: 'community', plan: 'free', featureKey: 'chat' },
  { path: '/affiliate',    label: 'Affiliate',      icon: Handshake, group: 'community', plan: 'free', featureKey: 'affiliate' },

  // ── Account ───────────────────────────────────────────────────────────────
  { path: '/profile',       label: 'Profile',          icon: User, group: 'account', plan: 'free', featureKey: 'profile' },
  { path: '/settings',      label: 'Settings',         icon: Settings, group: 'account', plan: 'free', featureKey: 'settings' },
  { path: '/wallet',        label: 'Wallet',           icon: Wallet, group: 'account', plan: 'starter', featureKey: 'wallet' },
  { path: '/notifications', label: 'Notifications',    icon: BellRing, group: 'account', plan: 'free', featureKey: 'notifications' },
  { path: '/kyc',           label: 'KYC Verification', icon: IdCard, group: 'account', plan: 'free', featureKey: 'kyc' },
  { path: '/sub-accounts',  label: 'Sub-Accounts',     icon: UsersRound, group: 'account', plan: 'elite', featureKey: 'sub-accounts' },
  { path: '/elite',         label: 'Elite Hub',        icon: Star, group: 'account', plan: 'elite', featureKey: 'elite' },
  { path: '/upgrade',       label: 'Upgrade Plan',     icon: CreditCard, group: 'account', plan: 'free', featureKey: 'settings' },
  { path: '/support',       label: 'Support',          icon: LifeBuoy, group: 'account', plan: 'free' },
  { path: '/academy',       label: 'Academy',          icon: GraduationCap, group: 'account', plan: 'free', featureKey: 'academy' },
  { path: '/mobile-app',    label: 'Mobile App',       icon: Smartphone, group: 'account', plan: 'free', featureKey: 'mobile' },
  { path: '/docs',          label: 'Documentation',    icon: BookOpen, group: 'account', plan: 'free', featureKey: 'dashboard' },
  // Visible to every member (Volume 01, V1-03).
  { path: '/system-status', label: 'System Status',    icon: Activity, group: 'account', plan: 'free', featureKey: 'status' },

  // ── Operations (admin + superadmin) ───────────────────────────────────────
  { path: '/admin',           label: 'Admin Panel',         icon: Wrench, group: 'operations', adminOnly: true },
  { path: '/audit',           label: 'Audit Log',           icon: ScrollText, group: 'operations', adminOnly: true },
  { path: '/security',        label: 'Security Operations', icon: ShieldCheck, group: 'operations', adminOnly: true },
  { path: '/auto-heal',       label: 'Auto-Heal',           icon: HeartPulse, group: 'operations', adminOnly: true },
  { path: '/observability',   label: 'Observability',       icon: SatelliteDish, group: 'operations', adminOnly: true },
  { path: '/ml-ops',          label: 'ML-Ops',              icon: Boxes, group: 'operations', adminOnly: true },
  { path: '/red-team',        label: 'Red Team',            icon: ShieldAlert, group: 'operations', adminOnly: true },
  { path: '/support-console', label: 'Support Console',     icon: Headphones, group: 'operations', adminOnly: true },
  { path: '/whitelabel',      label: 'Whitelabel',          icon: Tag, group: 'operations', adminOnly: true },

  // ── Super Admin (superadmin only) ─────────────────────────────────────────
  { path: '/ai-core',         label: 'AI Core',         icon: Brain, group: 'superadmin', superAdminOnly: true },
  { path: '/master-control',  label: 'Master Control',  icon: Gauge, group: 'superadmin', superAdminOnly: true },
  { path: '/reliability',     label: 'Reliability',     icon: Microscope, group: 'superadmin', superAdminOnly: true },
  { path: '/admin/assistant', label: 'Admin Assistant', icon: MessageSquare, group: 'superadmin', superAdminOnly: true },
];

/** True when this role may see the item at all (plan locks are separate). */
export function itemVisibleToRole(item: NavItem, admin: boolean, superAdmin: boolean): boolean {
  if (item.superAdminOnly && !superAdmin) return false;
  if (item.adminOnly && !admin) return false;
  if (item.hideForSuperAdmin && superAdmin) return false;
  return true;
}
