import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Check,
  KeyRound,
  Loader2,
  LogOut,
  Mail,
  ShieldCheck,
  User,
} from 'lucide-react';
import { changePassword } from '../api/auth.js';
import { Badge } from '../components/ui/Badge.jsx';
import { Button } from '../components/ui/Button.jsx';
import { Card, CardHeader } from '../components/ui/Card.jsx';
import { Input } from '../components/ui/Input.jsx';
import { PageHeader } from '../components/ui/PageHeader.jsx';
import { useAuth } from '../context/AuthContext.jsx';
import { useTheme } from '../context/ThemeContext.jsx';
import { useToast } from '../context/ToastContext.jsx';

function getInitials(name = '') {
  return name
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() || '')
    .join('') || 'U';
}

export function ProfilePage() {
  const { user, updateProfile, logout } = useAuth();
  const { setTheme } = useTheme();
  const toast = useToast();
  const navigate = useNavigate();

  const [fullName, setFullName] = useState(user?.full_name || '');
  const [bio, setBio] = useState(user?.bio || '');
  const [preferredTheme, setPreferredTheme] = useState(user?.preferred_theme || 'system');
  const [isSaving, setIsSaving] = useState(false);

  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmNewPassword, setConfirmNewPassword] = useState('');
  const [isChangingPw, setIsChangingPw] = useState(false);

  useEffect(() => {
    if (user) {
      setFullName(user.full_name || '');
      setBio(user.bio || '');
      setPreferredTheme(user.preferred_theme || 'system');
    }
  }, [user]);

  const pwChecks = [
    { label: 'At least 8 characters', ok: newPassword.length >= 8 },
    { label: 'Contains a letter', ok: /[a-zA-Z]/.test(newPassword) },
    { label: 'Contains a number', ok: /\d/.test(newPassword) },
  ];

  const handleSaveProfile = async (e) => {
    e.preventDefault();
    if (fullName.trim().length < 2) {
      toast.error('Full name must be at least 2 characters.');
      return;
    }

    setIsSaving(true);
    try {
      const updated = await updateProfile({
        full_name: fullName.trim(),
        bio: bio.trim(),
        preferred_theme: preferredTheme,
      });
      if (updated.preferred_theme) setTheme(updated.preferred_theme);
      toast.success('Profile updated successfully.');
    } catch (err) {
      toast.error(err?.message || 'Unable to update your profile.');
    } finally {
      setIsSaving(false);
    }
  };

  const handleChangePassword = async (e) => {
    e.preventDefault();
    if (!currentPassword) {
      toast.error('Please enter your current password.');
      return;
    }
    if (!pwChecks.every((c) => c.ok)) {
      toast.error('New password must meet all strength requirements.');
      return;
    }
    if (newPassword !== confirmNewPassword) {
      toast.error('New passwords do not match.');
      return;
    }

    setIsChangingPw(true);
    try {
      const res = await changePassword({ currentPassword, newPassword });
      setCurrentPassword('');
      setNewPassword('');
      setConfirmNewPassword('');
      toast.success(res.message || 'Password updated successfully.');
    } catch (err) {
      toast.error(err?.message || 'Failed to change password.');
    } finally {
      setIsChangingPw(false);
    }
  };

  const handleLogout = async () => {
    await logout();
    toast.info('Signed out securely.');
    navigate('/login', { replace: true });
  };

  const joinedLabel = user?.created_at
    ? new Date(user.created_at).toLocaleDateString(undefined, {
        year: 'numeric',
        month: 'short',
        day: 'numeric',
      })
    : '—';

  return (
    <div className="space-y-6">
      <PageHeader
        title="Profile & Security"
        description="Manage account details, change your password, and control active sessions."
        badge="Synced with SQLite"
        badgeTone="success"
        actions={
          <Button variant="secondary" size="sm" onClick={handleLogout}>
            <LogOut className="h-3.5 w-3.5" />
            Sign Out
          </Button>
        }
      />

      <div className="grid gap-6 lg:grid-cols-12">
        <Card className="lg:col-span-4">
          <div className="flex flex-col items-center text-center">
            <div className="flex h-16 w-16 items-center justify-center rounded-full bg-brand-600 text-lg font-semibold text-white shadow-sm dark:bg-brand-500">
              {getInitials(user?.full_name)}
            </div>
            <h3 className="mt-4 text-base font-semibold text-slate-900 dark:text-white">
              {user?.full_name}
            </h3>
            <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">{user?.email}</p>

            <div className="mt-3 flex flex-wrap justify-center gap-1.5">
              <Badge tone="brand">
                <ShieldCheck className="h-3 w-3" />
                {user?.role || 'user'}
              </Badge>
              <Badge tone={user?.is_active ? 'success' : 'danger'}>
                {user?.is_active ? 'Active' : 'Inactive'}
              </Badge>
            </div>

            <dl className="mt-6 w-full divide-y divide-slate-200/80 border-t border-slate-200/80 text-left text-xs dark:divide-slate-800 dark:border-slate-800">
              <div className="flex items-center justify-between py-2.5">
                <dt className="text-slate-500 dark:text-slate-400">Joined</dt>
                <dd className="font-medium text-slate-800 dark:text-slate-200">{joinedLabel}</dd>
              </div>
              <div className="flex items-center justify-between py-2.5">
                <dt className="text-slate-500 dark:text-slate-400">Account ID</dt>
                <dd className="font-mono text-[10px] text-slate-600 dark:text-slate-300">
                  {user?.id?.slice(0, 8)}...
                </dd>
              </div>
            </dl>
          </div>
        </Card>

        <div className="space-y-6 lg:col-span-8">
          {/* Account Details */}
          <Card>
            <CardHeader
              title="Account Details"
              description="Persisted through PUT /api/auth/profile."
            />
            <form className="mt-5 grid gap-4 sm:grid-cols-2" onSubmit={handleSaveProfile} noValidate>
              <Input
                id="profile-name"
                label="Full name"
                icon={User}
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                disabled={isSaving}
              />
              <Input
                id="profile-email"
                label="Email address"
                icon={Mail}
                value={user?.email || ''}
                hint="Email address is locked for security."
                disabled
              />
              <div className="sm:col-span-2">
                <label
                  htmlFor="profile-bio"
                  className="mb-1.5 block text-xs font-medium text-slate-700 dark:text-slate-300"
                >
                  Bio
                </label>
                <textarea
                  id="profile-bio"
                  rows={3}
                  maxLength={1000}
                  value={bio}
                  onChange={(e) => setBio(e.target.value)}
                  disabled={isSaving}
                  placeholder="Describe your research or document workspace..."
                  className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-brand-500 focus:outline-none dark:border-slate-700/80 dark:bg-[#0D121D] dark:text-slate-100"
                />
              </div>
              <div>
                <label
                  htmlFor="profile-theme"
                  className="mb-1.5 block text-xs font-medium text-slate-700 dark:text-slate-300"
                >
                  Preferred theme
                </label>
                <select
                  id="profile-theme"
                  value={preferredTheme}
                  onChange={(e) => setPreferredTheme(e.target.value)}
                  disabled={isSaving}
                  className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 dark:border-slate-700/80 dark:bg-[#0D121D] dark:text-slate-100"
                >
                  <option value="system">System</option>
                  <option value="light">Light</option>
                  <option value="dark">Dark</option>
                </select>
              </div>
              <div className="flex items-end sm:justify-end">
                <Button type="submit" size="md" disabled={isSaving}>
                  {isSaving ? (
                    <>
                      <Loader2 className="h-4 w-4 animate-spin" />
                      Saving...
                    </>
                  ) : (
                    'Save Profile'
                  )}
                </Button>
              </div>
            </form>
          </Card>

          {/* Change Password */}
          <Card>
            <CardHeader
              title="Change Password"
              description="Re-hashed with Argon2id. Changing your password signs out all other active sessions."
            />
            <form className="mt-5 grid gap-4 sm:grid-cols-2" onSubmit={handleChangePassword} noValidate>
              <div className="sm:col-span-2">
                <Input
                  id="current-password"
                  label="Current password"
                  type="password"
                  icon={KeyRound}
                  autoComplete="current-password"
                  value={currentPassword}
                  onChange={(e) => setCurrentPassword(e.target.value)}
                  disabled={isChangingPw}
                />
              </div>
              <Input
                id="new-password"
                label="New password"
                type="password"
                icon={KeyRound}
                autoComplete="new-password"
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                disabled={isChangingPw}
              />
              <Input
                id="confirm-new-password"
                label="Confirm new password"
                type="password"
                icon={KeyRound}
                autoComplete="new-password"
                value={confirmNewPassword}
                onChange={(e) => setConfirmNewPassword(e.target.value)}
                disabled={isChangingPw}
              />
              <div className="sm:col-span-2 flex flex-wrap items-center justify-between gap-4">
                <ul className="flex flex-wrap gap-3">
                  {pwChecks.map((c) => (
                    <li
                      key={c.label}
                      className={`flex items-center gap-1 text-[11px] ${
                        c.ok ? 'text-emerald-600 dark:text-emerald-400' : 'text-slate-400'
                      }`}
                    >
                      <Check className="h-3 w-3" />
                      {c.label}
                    </li>
                  ))}
                </ul>
                <Button type="submit" variant="secondary" size="sm" disabled={isChangingPw}>
                  {isChangingPw ? (
                    <>
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      Updating...
                    </>
                  ) : (
                    'Update Password'
                  )}
                </Button>
              </div>
            </form>
          </Card>
        </div>
      </div>
    </div>
  );
}
