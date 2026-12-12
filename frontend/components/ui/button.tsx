import type { ComponentProps } from "react";
import { Slot } from "@radix-ui/react-slot";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

// Local shadcn/ui Button variants share the workbench's focus and color tokens.
const buttonVariants = cva("inline-flex shrink-0 items-center justify-center disabled:pointer-events-none", {
  variants: {
    variant: { default: "button primary", outline: "button", icon: "icon-button" },
  },
  defaultVariants: { variant: "default" },
});

export function Button({ className, variant, asChild, ...props }:
  ComponentProps<"button"> & VariantProps<typeof buttonVariants> & { asChild?: boolean }) {
  const Comp = asChild ? Slot : "button";
  return <Comp data-slot="button" className={cn(buttonVariants({ variant }), className)} {...props} />;
}
