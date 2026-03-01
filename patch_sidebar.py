import sys

content = open("frontend/src/components/Sidebar.tsx").read()

import_new = """import {
  FileText,
  Settings,
  ChevronLeft,
  ChevronRight,
  Sparkles,
  Image,
  Workflow,
  Share2,
  Calendar,
  Activity
} from 'lucide-react';"""

content = content.replace("""import {
  FileText,
  Settings,
  ChevronLeft,
  ChevronRight,
  Sparkles,
  Image,
  Workflow,
} from 'lucide-react';""", import_new)

navItems_old = """const navItems: NavItem[] = [
  {
    id: 'dashboard',
    label: 'SEO博客',
    icon: <FileText className="w-5 h-5" />,
    subItems: [
      { id: 'seo-workflow', label: 'AI工作流', icon: <Workflow className="w-4 h-4" />, path: '/' },
      { id: 'seo-images', label: '配图生成', icon: <Image className="w-4 h-4" />, path: '/image-studio' },
    ],
  },
  {
    id: 'settings',
    label: '设置',
    icon: <Settings className="w-5 h-5" />,
    path: '/settings',
  },
];"""

navItems_new = """const navItems: NavItem[] = [
  {
    id: 'dashboard',
    label: 'SEO博客',
    icon: <FileText className="w-5 h-5" />,
    subItems: [
      { id: 'seo-workflow', label: 'AI工作流', icon: <Workflow className="w-4 h-4" />, path: '/' },
      { id: 'seo-images', label: '配图生成', icon: <Image className="w-4 h-4" />, path: '/image-studio' },
    ],
  },
  {
    id: 'social',
    label: '社媒营销',
    icon: <Share2 className="w-5 h-5" />,
    subItems: [
      { id: 'social-agent', label: '社媒 Agent', icon: <Activity className="w-4 h-4" />, path: '/social-agent' },
      { id: 'social-calendar', label: '发布排期表', icon: <Calendar className="w-4 h-4" />, path: '/social-calendar' },
    ],
  },
  {
    id: 'settings',
    label: '设置',
    icon: <Settings className="w-5 h-5" />,
    path: '/settings',
  },
];"""

content = content.replace(navItems_old, navItems_new)
open("frontend/src/components/Sidebar.tsx", "w").write(content)
