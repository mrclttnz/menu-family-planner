/** `/admin` and anything under it, but not `/administrator` or a household path: the entry of the superadmin app. */
export const isAdminPath = (pathname: string): boolean => /^\/admin(\/|$)/.test(pathname)
