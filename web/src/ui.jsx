// Small UI kit in the style of shadcn/ui: Tailwind classes on Radix primitives (keyboard and screen reader support included)
import { clsx } from "clsx";
import { twMerge } from "tailwind-merge";
import { cva } from "class-variance-authority";
import { Dialog, Select as S, Switch as Sw, Tabs as T, ToggleGroup as TG, Tooltip as Tt } from "radix-ui";
import { Check, ChevronDown, X } from "lucide-react";

export const cn = (...c) => twMerge(clsx(c));

export const buttonVariants = cva(
  "inline-flex shrink-0 items-center justify-center gap-2 whitespace-nowrap rounded-lg text-sm font-medium transition-colors disabled:pointer-events-none disabled:opacity-50 [&_svg]:shrink-0",
  {
    variants: {
      variant: {
        default: "bg-primary text-primary-foreground shadow-sm hover:bg-primary/90",
        soft: "bg-primary-soft text-primary-ink hover:bg-primary-soft/70",
        secondary: "bg-muted text-foreground hover:bg-muted/70",
        outline: "border bg-card/80 text-foreground shadow-xs backdrop-blur hover:border-muted-foreground/60 hover:bg-muted",
        ghost: "text-muted-foreground hover:bg-muted hover:text-foreground",
        link: "h-auto px-0 text-primary-ink underline-offset-4 hover:underline",
      },
      size: { default: "h-9 px-4", sm: "h-8 px-3 text-[13px]", lg: "h-10 px-5", icon: "size-9", "icon-sm": "size-8" },
    },
    defaultVariants: { variant: "default", size: "default" },
  },
);
export const Button = ({ className, variant, size, ...p }) => <button type="button" className={cn(buttonVariants({ variant, size }), className)} {...p} />;

export const badgeVariants = cva("inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-xs font-medium whitespace-nowrap", {
  variants: {
    variant: {
      default: "border-transparent bg-primary-soft text-primary-ink",
      outline: "text-muted-foreground",
      solid: "border-transparent bg-primary text-primary-foreground",
    },
  },
  defaultVariants: { variant: "default" },
});
export const Badge = ({ className, variant, ...p }) => <span className={cn(badgeVariants({ variant }), className)} {...p} />;

export const Card = ({ className, ...p }) => <section className={cn("rounded-2xl border bg-card text-foreground shadow-[0_1px_2px_rgb(15_23_42/.04),0_8px_24px_-12px_rgb(15_23_42/.10)]", className)} {...p} />;
export const CardHeader = ({ className, ...p }) => <div className={cn("flex flex-col gap-1 px-6 pt-5", className)} {...p} />;
export const CardTitle = ({ className, as: H = "h3", ...p }) => <H className={cn("text-base leading-snug font-semibold", className)} {...p} />;
export const CardDescription = ({ className, ...p }) => <p className={cn("text-sm text-muted-foreground", className)} {...p} />;
export const CardContent = ({ className, ...p }) => <div className={cn("px-6 pt-4 pb-6", className)} {...p} />;

// ---------------------------------------------------------------- tabs
export const Tabs = T.Root;
export const TabsList = ({ className, ...p }) => <T.List className={cn("inline-flex h-10 items-center gap-1 rounded-xl bg-muted p-1", className)} {...p} />;
export const TabsTrigger = ({ className, ...p }) => (
  <T.Trigger className={cn("inline-flex h-8 items-center gap-2 rounded-lg px-3.5 text-sm font-medium whitespace-nowrap text-muted-foreground transition-all hover:text-foreground data-[state=active]:bg-background data-[state=active]:text-foreground data-[state=active]:shadow-sm [&_svg]:size-4", className)} {...p} />
);
export const TabsContent = T.Content;

// ---------------------------------------------------------------- tooltip
export const TooltipProvider = Tt.Provider;
export function Tooltip({ text, children, side = "bottom" }) {
  return (
    <Tt.Root>
      <Tt.Trigger asChild>{children}</Tt.Trigger>
      <Tt.Portal>
        <Tt.Content side={side} sideOffset={6} className="z-50 animate-fade-in rounded-md bg-foreground px-2.5 py-1.5 text-xs text-background shadow-md">{text}</Tt.Content>
      </Tt.Portal>
    </Tt.Root>
  );
}

// ---------------------------------------------------------------- select (options: [value, text])
export function Select({ label, value, onChange, options, className, dark }) {
  return (
    <label className={cn("grid min-w-0 gap-1.5 text-xs font-medium text-muted-foreground", className)}>
      {label}
      <S.Root value={value} onValueChange={onChange}>
        <S.Trigger className="flex h-9 w-full min-w-0 items-center justify-between gap-2 rounded-lg border bg-card px-3 text-sm font-normal text-foreground shadow-xs transition-colors hover:border-muted-foreground/60 data-[placeholder]:text-muted-foreground">
          <span className="truncate"><S.Value /></span>
          <S.Icon><ChevronDown className="size-4 opacity-60" /></S.Icon>
        </S.Trigger>
        <S.Portal>
          <S.Content position="popper" sideOffset={6} className={cn("z-50 max-h-80 min-w-(--radix-select-trigger-width) animate-pop-in overflow-hidden rounded-xl border bg-card text-foreground shadow-xl", dark && "dark")}>
            <S.Viewport className="p-1">
              {options.map(([v, t]) => (
                <S.Item key={v} value={v} className="relative flex cursor-default items-center rounded-md py-1.5 pr-8 pl-2.5 text-sm outline-none select-none data-[highlighted]:bg-muted data-[state=checked]:font-medium">
                  <S.ItemText>{t}</S.ItemText>
                  <S.ItemIndicator className="absolute right-2.5"><Check className="size-4 text-primary" /></S.ItemIndicator>
                </S.Item>
              ))}
            </S.Viewport>
          </S.Content>
        </S.Portal>
      </S.Root>
    </label>
  );
}

export function Switch({ label, checked, onChange }) {
  return (
    <label className="flex h-9 cursor-pointer items-center gap-2.5 text-sm text-foreground">
      <Sw.Root checked={checked} onCheckedChange={onChange} className="peer inline-flex h-5 w-9 shrink-0 items-center rounded-full border border-transparent bg-muted-foreground/40 transition-colors data-[state=checked]:bg-primary">
        <Sw.Thumb className="block size-4 rounded-full bg-white shadow transition-transform data-[state=checked]:translate-x-4 data-[state=unchecked]:translate-x-0.5" />
      </Sw.Root>
      {label}
    </label>
  );
}

// ---------------------------------------------------------------- segmented control (options: [value, text])
export function Segmented({ value, onChange, options, label }) {
  return (
    <TG.Root type="single" value={value} onValueChange={(v) => v && onChange(v)} aria-label={label} className="inline-flex gap-1 rounded-xl bg-muted p-1">
      {options.map(([v, t]) => (
        <TG.Item key={v} value={v} className="h-8 rounded-lg px-3.5 text-sm font-medium text-muted-foreground transition-all hover:text-foreground data-[state=on]:bg-background data-[state=on]:text-primary-ink data-[state=on]:shadow-sm">{t}</TG.Item>
      ))}
    </TG.Root>
  );
}

// ---------------------------------------------------------------- sheet: a panel that slides in from the right
export function Sheet({ open, onClose, title, children, label }) {
  return (
    <Dialog.Root open={open} onOpenChange={(o) => !o && onClose()}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 animate-fade-in bg-slate-950/25 backdrop-blur-[1px]" />
        <Dialog.Content aria-describedby={undefined} aria-label={label}
          className="fixed inset-y-0 right-0 z-50 flex w-full animate-slide-in flex-col bg-background shadow-2xl outline-none sm:w-[460px] sm:rounded-l-2xl">
          <Dialog.Title className="sr-only">{title}</Dialog.Title>
          <Dialog.Close asChild>
            <Button variant="secondary" size="icon-sm" className="absolute top-4 right-4 z-10 rounded-full" aria-label="Đóng"><X className="size-4" /></Button>
          </Dialog.Close>
          {children}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

export const Kbd = ({ className, ...p }) => <kbd className={cn("inline-flex h-5 min-w-5 items-center justify-center rounded border bg-muted px-1 font-sans text-[11px] font-medium text-muted-foreground", className)} {...p} />;
