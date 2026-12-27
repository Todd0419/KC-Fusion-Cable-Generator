"""Draw old and candidate wire centerlines without altering model geometry."""
def draw(lines,before,after,drift):
    lines(before,(175,100,234),True)
    lines(after,(30,235,189),True)
    a,b=drift['point_before'],drift['point_after']
    if drift['sample_mm']>1e-6:
        yellow=(255,211,65)
        lines([a,b],yellow,True)
        for i in range(3):
            x=list(b);y=list(b)
            x[i]-=.65;y[i]+=.65
            lines([x,y],yellow,True)
