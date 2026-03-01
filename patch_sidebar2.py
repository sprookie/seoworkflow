import sys

content = open("frontend/src/components/Sidebar.tsx").read()

old_nav = """const navItems: NavItem[] = [
  {
    id: 'dashboard',
    label: 'SEO博客',
    icon: <FileText className="w-5 h-5" />,
    subItems: [
      { id: 'seo-workflow', label: 'AI工作流', icon: <Workflow className="w-4 h-4" />, path: '/' },
      { id: 'seo-images', label: '配图生成', icon: <Image className="w-4 h-4" />, path: '/image-studio' },
    ],
  },"""

new_nav = """const navItems: NavItem[] = [
  {
    id: 'dashboard',
    label: 'SEO博客',
    icon: <FileText className="w-5 h-5" />,
    path: '/',
  },
  {
    id: 'image-studio',
    label: '配图生成',
    icon: <Image className="w-5 h-5" />,
    path: '/image-studio',
  },"""

content = content.replace(old_nav, new_nav)
open("frontend/src/components/Sidebar.tsx", "w").write(content)
