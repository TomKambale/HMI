"""Turning uploaded files into library assets.

formats   identifies and inspects a file from its contents
svg       cleans, describes and renders SVG
raster    checks and describes PNG, JPEG, WebP and GIF
names     reads a likely name and design from a file name
storage   keeps files under their content hash
archives  reads ZIP files safely
manifests reads CSV, JSON and Excel files that describe the icons beside them
jobs      runs an upload from start to finish
"""
