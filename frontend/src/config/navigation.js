import {
  FileText,
  History,
  LayoutDashboard,
  MessageSquareText,
  Settings,
  UserCircle,
} from 'lucide-react';

export const PRIMARY_NAV_ITEMS = [
  {
    label: 'Dashboard',
    path: '/dashboard',
    icon: LayoutDashboard,
    description: 'Platform overview & system health',
  },
  {
    label: 'Documents',
    path: '/documents',
    icon: FileText,
    description: 'Upload, parse, chunk & manage PDFs',
  },
  {
    label: 'AI Chat',
    path: '/chat',
    icon: MessageSquareText,
    description: 'Grounded Q&A with Gemini & FAISS',
  },
  {
    label: 'Chat History',
    path: '/history',
    icon: History,
    description: 'Saved conversations & citations',
  },
];

export const ACCOUNT_NAV_ITEMS = [
  {
    label: 'Settings',
    path: '/settings',
    icon: Settings,
    description: 'Appearance, RAG & API readiness',
  },
  {
    label: 'Profile',
    path: '/profile',
    icon: UserCircle,
    description: 'Account details & preferences',
  },
];

export const ROUTE_TITLES = {
  '/dashboard': { title: 'Dashboard', section: 'Workspace' },
  '/documents': { title: 'Documents', section: 'Knowledge Base' },
  '/chat': { title: 'AI Chat', section: 'Workspace' },
  '/history': { title: 'Chat History', section: 'Workspace' },
  '/settings': { title: 'Settings', section: 'Configuration' },
  '/profile': { title: 'Profile', section: 'Account' },
};
