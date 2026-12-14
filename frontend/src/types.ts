export interface Household {
  id: number;
  name: string;
  created_at: string;
}

/** A person who can log in, linked to exactly one family member (S35). */
export interface AuthUser {
  id: number;
  email: string;
  role: 'owner' | 'member';
  member_id: number;
  is_active: boolean;
  must_change_password: boolean;
}

export interface AuthSession {
  access_token: string;
  household: Household;
  user: AuthUser;
}

/** `/auth/me`: the household fields plus the logged-in user. */
export type Me = Household & { user: AuthUser };

export interface Member {
  id: number;
  household_id: number;
  name: string;
  avatar_color?: string;
  is_child: boolean;
  /** Created by the migration for an owner whose household had zero or several members (S36). */
  is_temporary: boolean;
  /** A login is linked to this member. */
  has_user: boolean;
  created_at: string;
  updated_at: string;
}

/** A user as the owner sees it in the household's user list. */
export interface ManagedUser {
  id: number;
  email: string;
  role: 'owner' | 'member';
  is_active: boolean;
  must_change_password: boolean;
  member_id: number;
  member_name: string;
  created_at: string;
}

export interface ManagedUserUpdate extends ManagedUser {
  /** Set when the user moved off a temporary member: the owner may be offered to delete it. */
  freed_temporary_member: { id: number; name: string } | null;
}

export interface MealType {
  id: number;
  code: string;
  name: string;
  default_sort_order: number;
  is_default_active: boolean;
}

export interface DishStatus {
  id: number;
  household_id: number;
  status_lookup_id: number;
  code: string;
  name: string;
  custom_label?: string;
  color: string;
  is_default: boolean;
  is_active: boolean;
}

export interface CourseType {
  id: number;
  name: string;
  sort_order: number;
  is_active: boolean;
  is_custom: boolean;
}

export interface SourceType {
  id: number;
  name: string;
  icon?: string;
  is_active: boolean;
  is_custom: boolean;
}

export interface MemberPreference {
  member_id: number;
  member_name: string;
  avatar_color?: string;
  rating: 'favorite' | 'neutral' | 'dislike';
}

export interface DishSourceInfo {
  source_type_id?: number;
  source_type_name?: string;
  source_type_icon?: string;
  source_reference?: string;
  source_url?: string;
}

export interface Tag {
  id: number;
  household_id?: number;
  name: string;
  color: string;
}

export interface Dish {
  id: number;
  household_id: number;
  title: string;
  description?: string;
  notes?: string;
  status: {
    id: number;
    code: string;
    name: string;
    color: string;
  };
  courses: Array<{
    id: number;
    name: string;
  }>;
  tags?: Tag[];
  source: DishSourceInfo;
  preferences: MemberPreference[];
  created_at: string;
  updated_at: string;
}

export interface DishPayload {
  title: string;
  description?: string;
  notes?: string;
  status_id: number;
  course_ids: number[];
  tags?: Array<{ name: string; color?: string }>;
  source_type_id?: number;
  source_reference?: string;
  source_url?: string;
}

export interface SlotDishNote {
  id: number;
  meal_slot_dish_id: number;
  meal_date: string;
  meal_type_name: string;
  note: string;
  created_at: string;
}

export interface SlotDishRating {
  id: number;
  meal_slot_dish_id: number;
  member_id: number;
  member_name: string;
  avatar_color?: string;
  rating: 'thumbs_up' | 'neutral' | 'thumbs_down';
  created_at: string;
}

export interface SlotDish {
  id: number;
  dish_id: number;
  dish_title: string;
  sort_order: number;
  notes?: string;
  assigned_member_ids?: number[];
  notes_list?: SlotDishNote[];
  ratings?: SlotDishRating[];
  compatibility: {
    status: 'warning' | 'hit' | 'ok';
    severity: 'warning' | 'success' | 'info';
    message: string;
    disliking_members?: Array<{ member_id: number; name: string }>;
    loving_members?: Array<{ member_id: number; name: string }>;
    attendee_count: number;
    is_conflict: boolean;
  };
}

export interface MealSlot {
  id: number;
  household_id: number;
  date: string;
  meal_type: MealType;
  sort_order: number;
  notes?: string;
  dishes: SlotDish[];
  attendee_count: number;
  absent_member_ids: number[];
}

export interface MemberAttendanceSummary {
  member_id: number;
  member_name: string;
  avatar_color?: string;
  is_attending: boolean;
}

export interface MealSlotAttendance {
  meal_slot_id: number;
  date: string;
  meal_type_id: number;
  meal_type_name: string;
  attendee_count: number;
  total_household_members: number;
  members: MemberAttendanceSummary[];
}

export interface DefaultAbsenceEntry {
  member_id: number;
  weekday: number; // 0 = Monday ... 6 = Sunday
  meal_type_id: number;
}

export interface DefaultAttendanceData {
  meal_types: MealType[];
  absences: DefaultAbsenceEntry[];
}

export interface AbsentMemberRef {
  member_id: number;
  member_name: string;
}

export interface OverwritePreviewRow {
  date: string;
  meal_type_id: number;
  meal_type_name: string;
  current_absent: AbsentMemberRef[];
  default_absent: AbsentMemberRef[];
}

export interface OverwritePreview {
  has_existing_absences: boolean;
  rows: OverwritePreviewRow[];
}

export interface DishImportRowError {
  row: number;
  dish_title?: string;
  error: string;
}

export interface DishImportResult {
  total_rows: number;
  created: number;
  updated: number;
  skipped: number;
  errors: DishImportRowError[];
  created_courses: string[];
  created_sources: string[];
}


/** Superadmin API (S80, GH#186): aggregates only, the household name is the one text of a family shown. */
export interface AdminAccount {
  id: number
  email: string
  last_login_at: string | null
}

export interface AdminSession {
  access_token: string
  token_type: string
  admin: AdminAccount
}

export interface AdminOverview {
  households: number
  households_inactive: number
  households_no_access_data: number
  inactive_after_days: number
  users_total: number
  owners: number
  member_users: number
  users_active: number
  users_inactive: number
  members: number
  dishes: number
  tags: number
  planned_meals: number
  first_meal_date: string | null
  last_meal_date: string | null
  planned_meals_last_4_weeks: number
  generated_at: string
}

export interface AdminHouseholdStats {
  id: number
  name: string
  created_at: string
  users_total: number
  owners: number
  member_users: number
  users_active: number
  users_inactive: number
  members: number
  dishes: number
  tags: number
  planned_meals: number
  first_meal_date: string | null
  last_meal_date: string | null
  planned_meals_last_4_weeks: number
  last_login_at: string | null
}

export interface AdminHouseholdsPage {
  total: number
  page: number
  page_size: number
  items: AdminHouseholdStats[]
}
