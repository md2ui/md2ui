<!-- What the heading peel gave, written with brackets: a picture inside the
     heading's group draws above its title, in its section. Expected: "Two" is a
     sibling section of "One" with its picture at its top; the picture written
     right above "Three" with no brackets is not Three's: it stands in "# Page",
     between the two sections. -->
# Page

## One
Text of one.

[
![Two](?md2ui.placeholder=two&md2ui.aspect_ratio=16:9)

## Two
Text of two.
]

![Three](?md2ui.placeholder=three&md2ui.aspect_ratio=16:9)
## Three
Text of three.
