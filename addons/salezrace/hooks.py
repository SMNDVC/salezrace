# -*- coding: utf-8 -*-


def post_init_hook(env):
    env["salezrace.email"].migrate_from_racer_emails()
